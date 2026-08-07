from __future__ import annotations

from decimal import Decimal
from unittest.mock import patch

import pytest

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.services import cash as cash_service
from apps.trade.models import PurchaseStatus
from apps.trade.selectors import pending_for_order, purchase_total
from apps.trade.services.purchases import (
    PurchaseItemInput,
    create_draft,
    delete_draft,
    post,
    update_draft,
    void,
)
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, LotSource, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    SupplierFactory,
    UserFactory,
    service_main_warehouse,
)


def _item(
    *,
    part=None,
    quantity: str = "2",
    unit_cost: str = "150.00",
    condition: str = LotCondition.NEW,
    sale_price: str | None = None,
    reserved_for_order=None,
) -> PurchaseItemInput:
    return PurchaseItemInput(
        part=part or PartFactory(),
        condition=condition,
        quantity=quantity,
        unit_cost=unit_cost,
        sale_price=sale_price,
        reserved_for_order=reserved_for_order,
    )


@pytest.mark.django_db
def test_post_creates_lot_and_purchase_in_per_item() -> None:
    user = UserFactory()
    supplier = SupplierFactory()
    main = service_main_warehouse()
    part_new = PartFactory()
    part_used = PartFactory()

    purchase = create_draft(
        supplier=supplier,
        user=user,
        items=[
            _item(part=part_new, quantity="3", unit_cost="100.00"),
            _item(
                part=part_used,
                quantity="1",
                unit_cost="50.00",
                condition=LotCondition.USED,
                sale_price="80.00",
            ),
        ],
    )
    assert purchase.status == PurchaseStatus.DRAFT
    assert StockMovement.objects.count() == 0

    posted = post(purchase=purchase, user=user)

    assert posted.status == PurchaseStatus.POSTED
    assert posted.posted_at is not None
    items = list(posted.items.select_related("lot").order_by("id"))
    assert len(items) == 2
    assert items[0].lot is not None
    assert items[1].lot is not None
    assert items[0].lot.source == LotSource.PURCHASE
    assert items[0].lot.source_ref == f"purchase:{posted.pk}"
    assert items[1].lot.condition == LotCondition.USED
    assert items[1].lot.sale_price == Decimal("80.00")

    assert stock_selectors.lot_balance(items[0].lot, warehouse=main, owner=None) == Decimal("3")
    assert stock_selectors.lot_balance(items[1].lot, warehouse=main, owner=None) == Decimal("1")
    assert StockMovement.objects.filter(kind=MovementKind.PURCHASE_IN).count() == 2


@pytest.mark.django_db
def test_br03_unit_cost_fixed_on_lot_and_unchanged() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item(unit_cost="123.45", quantity="5")],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    assert lot is not None
    assert lot.unit_cost == Decimal("123.45")

    # Последующие операции не меняют себестоимость партии (BR-03).
    stock_service.issue(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=Decimal("1"),
        kind=MovementKind.WRITE_OFF,
        document_ref="writeoff:test",
        user=user,
        comment="тест",
    )
    lot.refresh_from_db()
    assert lot.unit_cost == Decimal("123.45")
    assert StockLot.objects.get(pk=lot.pk).unit_cost == Decimal("123.45")


@pytest.mark.django_db
def test_br32_post_registers_purchase_expense() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            _item(quantity="2", unit_cost="100.00"),
            _item(quantity="1", unit_cost="50.50"),
        ],
    )
    expected = Decimal("250.50")

    with patch.object(cash_service, "register", wraps=cash_service.register) as mocked:
        posted = post(purchase=purchase, user=user)

    mocked.assert_called_once()
    kwargs = mocked.call_args.kwargs
    assert kwargs["direction"] == "out"
    assert kwargs["kind"] == "purchase_expense"
    assert kwargs["amount"] == expected
    assert kwargs["method"] == "cash"
    assert kwargs["document_ref"] == f"purchase:{posted.pk}"
    assert kwargs["user"] == user
    assert posted.cash_transaction_id is not None
    assert purchase_total(purchase=posted) == expected


@pytest.mark.django_db
def test_posted_document_is_immutable() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item()],
    )
    posted = post(purchase=purchase, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        update_draft(
            purchase=posted,
            comment="правка",
            items=[_item(quantity="9", unit_cost="1.00")],
        )
    assert exc.value.code == "purchase_not_draft"
    assert exc.value.rule == "AR-08"

    with pytest.raises(BusinessRuleViolation) as exc_del:
        delete_draft(purchase=posted)
    assert exc_del.value.code == "purchase_not_draft"

    posted.refresh_from_db()
    assert posted.status == PurchaseStatus.POSTED
    assert posted.items.count() == 1
    assert posted.items.get().quantity == Decimal("2")


@pytest.mark.django_db
def test_void_reverses_stock_and_cash() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item(quantity="4", unit_cost="10.00")],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    cash_id = posted.cash_transaction_id
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("4")

    with patch.object(cash_service, "reverse", wraps=cash_service.reverse) as mocked:
        voided = void(purchase=posted, user=user, reason="ошибка")

    mocked.assert_called_once()
    assert mocked.call_args.kwargs["transaction"].pk == cash_id
    assert mocked.call_args.kwargs["user"] == user
    assert voided.status == PurchaseStatus.VOIDED
    assert voided.voided_at is not None
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("0")


@pytest.mark.django_db
def test_void_forbidden_when_lot_partially_consumed() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item(quantity="5", unit_cost="20.00")],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    stock_service.issue(
        lot=lot,
        warehouse=main,
        quantity=Decimal("2"),
        kind=MovementKind.WRITE_OFF,
        document_ref="writeoff:partial",
        user=user,
        comment="частичный расход",
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        void(purchase=posted, user=user)

    assert exc.value.code == "purchase_lot_consumed"
    posted.refresh_from_db()
    assert posted.status == PurchaseStatus.POSTED
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("3")


@pytest.mark.django_db
def test_used_item_creates_lot_with_condition_and_sale_price() -> None:
    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[
            _item(
                condition=LotCondition.USED,
                quantity="1",
                unit_cost="40.00",
                sale_price="99.00",
            ),
        ],
    )
    posted = post(purchase=purchase, user=user)
    lot = posted.items.get().lot
    assert lot is not None
    assert lot.condition == LotCondition.USED
    assert lot.unit_cost == Decimal("40.00")
    assert lot.sale_price == Decimal("99.00")


@pytest.mark.django_db
def test_reserved_for_order_persisted_and_selector() -> None:
    user = UserFactory()
    order = RepairOrderFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item(reserved_for_order=order, quantity="1", unit_cost="10.00")],
    )
    item = purchase.items.get()
    assert item.reserved_for_order_id == order.pk

    pending = list(pending_for_order(order=order))
    assert len(pending) == 1
    assert pending[0].pk == item.pk


@pytest.mark.django_db
def test_br32_post_creates_persistent_cash_transaction() -> None:
    from apps.finance.models import CashKind, CashTransaction

    user = UserFactory()
    purchase = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item(quantity="2", unit_cost="100.00")],
    )
    posted = post(purchase=purchase, user=user)
    assert posted.cash_transaction_id is not None
    txn = CashTransaction.objects.get(pk=posted.cash_transaction_id)
    assert txn.kind == CashKind.PURCHASE_EXPENSE
    assert txn.amount == Decimal("200.00")
    assert txn.document_ref == f"purchase:{posted.pk}"


@pytest.mark.django_db
def test_draft_does_not_affect_stock_or_cash() -> None:
    user = UserFactory()
    with patch.object(cash_service, "register") as mocked_cash:
        create_draft(
            supplier=SupplierFactory(),
            user=user,
            items=[_item(quantity="10", unit_cost="5.00")],
        )
    mocked_cash.assert_not_called()
    assert StockMovement.objects.count() == 0
    assert StockLot.objects.count() == 0


@pytest.mark.django_db
def test_delete_draft_ok_delete_posted_forbidden() -> None:
    user = UserFactory()
    draft = create_draft(
        supplier=SupplierFactory(),
        user=user,
        items=[_item()],
    )
    pk = draft.pk
    delete_draft(purchase=draft)
    from apps.trade.models import Purchase

    assert not Purchase.objects.filter(pk=pk).exists()
