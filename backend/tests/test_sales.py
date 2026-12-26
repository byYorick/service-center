from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.finance.models import CashKind, CashTransaction, Payment, PaymentKind
from apps.finance.services import cash as cash_service
from apps.trade import selectors as sale_selectors
from apps.trade.models import SaleStatus
from apps.trade.services import sales as sales_service
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotSource, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.consignment import ConsignmentNotSellable, receive_from_client
from tests.factories import (
    ClientFactory,
    PartFactory,
    UserFactory,
    WarehouseFactory,
    make_receptionist,
    service_main_warehouse,
)


def _receive_lot(
    *,
    part=None,
    quantity: Decimal = Decimal("10"),
    unit_cost: str = "100.00",
    sale_price: str | None = "200.00",
    user=None,
    received_at=None,
) -> StockLot:
    user = user or UserFactory()
    part = part or PartFactory(sale_price=sale_price or "200.00")
    lot = stock_service.create_lot(
        part=part,
        condition="new",
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:test",
        sale_price=sale_price,
        received_at=received_at or timezone.now(),
    )
    stock_service.receive(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref=f"purchase:test:{lot.pk}",
        user=user,
        owner=None,
    )
    return lot


@pytest.mark.django_db
def test_create_draft_allocates_number() -> None:
    user = UserFactory()
    sale = sales_service.create_draft(user=user)
    assert sale.status == SaleStatus.DRAFT
    assert sale.number.startswith(f"{timezone.localdate().year}-")
    assert StockMovement.objects.count() == 0
    assert Payment.objects.count() == 0


@pytest.mark.django_db
def test_br04_fifo_selects_earlier_lot_manual_overrides() -> None:
    user = UserFactory()
    part = PartFactory(sale_price="150.00")
    older = _receive_lot(
        part=part,
        quantity=Decimal("2"),
        unit_cost="40.00",
        sale_price="150.00",
        user=user,
    )
    newer = _receive_lot(
        part=part,
        quantity=Decimal("5"),
        unit_cost="60.00",
        sale_price="150.00",
        user=user,
    )
    older.received_at = timezone.now() - timedelta(days=2)
    older.save(update_fields=["received_at", "updated_at"])
    newer.received_at = timezone.now()
    newer.save(update_fields=["received_at", "updated_at"])

    sale = sales_service.create_draft(user=user)
    fifo_items = sales_service.add_item(sale=sale, part=part, quantity=Decimal("3"))
    assert len(fifo_items) == 2
    assert fifo_items[0].lot_id == older.pk
    assert fifo_items[0].quantity == Decimal("2")
    assert fifo_items[1].lot_id == newer.pk
    assert fifo_items[1].quantity == Decimal("1")

    sale2 = sales_service.create_draft(user=user)
    (manual,) = sales_service.add_item(sale=sale2, lot=newer, quantity=Decimal("1"))
    assert manual.lot_id == newer.pk


@pytest.mark.django_db
def test_br09_consignment_not_sellable() -> None:
    user = make_receptionist()
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    receipt = receive_from_client(
        client=client,
        warehouse=warehouse,
        user=user,
        items=[{"part": PartFactory(), "quantity": Decimal("1"), "client_unit_price": "0"}],
    )
    lot = receipt.items.get().lot
    sale = sales_service.create_draft(user=user)

    with pytest.raises(ConsignmentNotSellable) as exc:
        sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("1"))

    assert exc.value.code == "consignment_not_sellable"
    assert exc.value.rule == "BR-09"
    assert sale.items.count() == 0


@pytest.mark.django_db
def test_br34_post_atomic_cash_failure_rolls_back_stock() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="50.00", sale_price="120.00", user=user)
    main = service_main_warehouse()
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("2"))

    with (
        patch.object(
            cash_service,
            "register",
            side_effect=BusinessRuleViolation(
                "искусственная ошибка кассы",
                code="cash_forced_fail",
                rule="BR-34",
            ),
        ),
        pytest.raises(BusinessRuleViolation) as exc,
    ):
        sales_service.post(sale=sale, user=user)

    assert exc.value.code == "cash_forced_fail"
    sale.refresh_from_db()
    assert sale.status == SaleStatus.DRAFT
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("5")
    assert not StockMovement.objects.filter(kind=MovementKind.SALE_OUT).exists()
    assert Payment.objects.count() == 0
    assert sale.items.get().unit_cost is None


@pytest.mark.django_db
def test_br35_unit_cost_fixed_at_post_unchanged_later() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("4"), unit_cost="77.50", sale_price="100.00", user=user)
    sale = sales_service.create_draft(user=user)
    (item,) = sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("1"))
    assert item.unit_cost is None

    posted = sales_service.post(sale=sale, user=user)
    item.refresh_from_db()
    assert item.unit_cost == Decimal("77.50")

    # Даже если «пересчитать» себестоимость партии (в норме запрещено BR-03) —
    # снимок позиции продажи не меняется (BR-35).
    StockLot.objects.filter(pk=lot.pk).update(unit_cost=Decimal("1.00"))
    item.refresh_from_db()
    assert item.unit_cost == Decimal("77.50")
    totals = sale_selectors.sale_totals(sale=posted)
    assert totals.cost_total == Decimal("77.50")


@pytest.mark.django_db
def test_br36_return_restores_lot_cost_and_cash() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="40.00", sale_price="100.00", user=user)
    main = service_main_warehouse()
    sale = sales_service.create_draft(user=user)
    (item,) = sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("2"), price="100.00")
    posted = sales_service.post(sale=sale, user=user, method="cash")

    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("3")
    assert CashTransaction.objects.filter(kind=CashKind.SALE_REVENUE).count() == 1
    balance_before = cash_service.balance()

    sale_return = sales_service.create_return(
        sale=posted,
        items=[{"sale_item": item, "quantity": Decimal("1")}],
        user=user,
        method="cash",
    )

    assert sale_return.items.get().unit_cost == Decimal("40.00")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("4")
    assert StockMovement.objects.filter(
        kind=MovementKind.SALE_RETURN,
        document_ref=f"salereturn:{sale_return.pk}",
    ).exists()
    refund = Payment.objects.get(sale=posted, kind=PaymentKind.REFUND)
    assert refund.amount == Decimal("100.00")
    assert refund.cash_transaction.kind == CashKind.SALE_REVENUE
    assert refund.cash_transaction.direction == "out"
    assert cash_service.balance() == balance_before - Decimal("100.00")


@pytest.mark.django_db
def test_post_creates_sale_revenue_not_repair_revenue() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("3"), unit_cost="10.00", sale_price="50.00", user=user)
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("1"))

    with patch.object(cash_service, "register", wraps=cash_service.register) as mocked:
        posted = sales_service.post(sale=sale, user=user, method="card")

    mocked.assert_called_once()
    kwargs = mocked.call_args.kwargs
    assert kwargs["kind"] == CashKind.SALE_REVENUE
    assert kwargs["direction"] == "in"
    assert kwargs["method"] == "card"
    assert kwargs["document_ref"] == f"sale:{posted.pk}"
    assert kwargs["kind"] != CashKind.REPAIR_REVENUE
    payment = Payment.objects.get(sale=posted)
    assert payment.kind == PaymentKind.FINAL
    assert payment.order_id is None
    assert payment.sale_id == posted.pk


@pytest.mark.django_db
def test_sale_margin_equals_revenue_minus_cost() -> None:
    user = UserFactory()
    part = PartFactory(sale_price="200.00")
    new_lot = _receive_lot(
        part=part,
        quantity=Decimal("2"),
        unit_cost="80.00",
        sale_price="200.00",
        user=user,
    )
    used_lot = _receive_lot(
        part=part,
        quantity=Decimal("2"),
        unit_cost="30.00",
        sale_price="120.00",
        user=user,
    )
    sale = sales_service.create_draft(user=user, discount="20.00")
    sales_service.add_item(sale=sale, lot=new_lot, quantity=Decimal("1"))
    sales_service.add_item(sale=sale, lot=used_lot, quantity=Decimal("1"))
    posted = sales_service.post(sale=sale, user=user)

    totals = sale_selectors.sale_totals(sale=posted)
    # 200 + 120 − 20 = 300; cost 80 + 30 = 110; margin 190
    assert totals.items_total == Decimal("320.00")
    assert totals.total == Decimal("300.00")
    assert totals.cost_total == Decimal("110.00")
    assert totals.margin == Decimal("190.00")
    assert totals.margin == totals.total - totals.cost_total

    line_margin = Decimal("0")
    for item in posted.items.all():
        assert item.unit_cost is not None
        line_margin += item.quantity * item.price - item.quantity * item.unit_cost
    assert (line_margin - totals.discount).quantize(Decimal("0.01")) == totals.margin


@pytest.mark.django_db
def test_void_reverses_stock_and_cash() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("4"), unit_cost="25.00", sale_price="80.00", user=user)
    main = service_main_warehouse()
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("2"))
    posted = sales_service.post(sale=sale, user=user)
    payment = Payment.objects.get(sale=posted)
    original_txn_id = payment.cash_transaction_id

    voided = sales_service.void(sale=posted, user=user, reason="ошибка кассира")

    assert voided.status == SaleStatus.VOIDED
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("4")
    assert StockMovement.objects.filter(
        kind=MovementKind.SALE_RETURN,
        document_ref=f"sale:{posted.pk}",
    ).exists()
    reverse_txn = CashTransaction.objects.get(reverses_id=original_txn_id)
    assert reverse_txn.kind == CashKind.SALE_REVENUE
    assert reverse_txn.direction == "out"


@pytest.mark.django_db
def test_default_price_prefers_lot_sale_price() -> None:
    user = UserFactory()
    part = PartFactory(sale_price="300.00")
    lot = _receive_lot(
        part=part,
        quantity=Decimal("1"),
        unit_cost="100.00",
        sale_price="250.00",
        user=user,
    )
    sale = sales_service.create_draft(user=user)
    (item,) = sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("1"))
    assert item.price == Decimal("250.00")

    lot_no_price = _receive_lot(
        part=part,
        quantity=Decimal("1"),
        unit_cost="100.00",
        sale_price=None,
        user=user,
    )
    sale2 = sales_service.create_draft(user=user)
    (item2,) = sales_service.add_item(sale=sale2, lot=lot_no_price, quantity=Decimal("1"))
    assert item2.price == Decimal("300.00")


@pytest.mark.django_db
def test_posted_sale_immutable() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("2"), user=user)
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=lot, quantity=Decimal("1"))
    posted = sales_service.post(sale=sale, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        sales_service.add_item(sale=posted, lot=lot, quantity=Decimal("1"))
    assert exc.value.code == "sale_not_draft"
    assert exc.value.rule == "AR-08"


@pytest.mark.django_db
def test_br45_sale_draft_post_void_semantics() -> None:
    """BR-45: черновик без движений; post создаёт; void обратные; posted не редактируется."""
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="40.00", sale_price="100.00", user=user)

    draft = sales_service.create_draft(user=user)
    sales_service.add_item(sale=draft, lot=lot, quantity=Decimal("2"), price="100.00")
    assert draft.status == SaleStatus.DRAFT
    assert StockMovement.objects.filter(document_ref=f"sale:{draft.pk}").count() == 0
    assert Payment.objects.filter(sale=draft).count() == 0
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("5")

    posted = sales_service.post(sale=draft, user=user)
    assert posted.status == SaleStatus.POSTED
    assert StockMovement.objects.filter(
        kind=MovementKind.SALE_OUT,
        document_ref=f"sale:{posted.pk}",
    ).exists()
    payment = Payment.objects.get(sale=posted)
    assert payment.cash_transaction_id is not None
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("3")

    with pytest.raises(BusinessRuleViolation) as exc:
        sales_service.add_item(sale=posted, lot=lot, quantity=Decimal("1"))
    assert exc.value.code == "sale_not_draft"
    assert exc.value.rule == "AR-08"

    original_txn_id = payment.cash_transaction_id
    voided = sales_service.void(sale=posted, user=user, reason="ошибка кассира")
    assert voided.status == SaleStatus.VOIDED
    assert voided.voided_at is not None
    assert StockMovement.objects.filter(
        kind=MovementKind.SALE_RETURN,
        document_ref=f"sale:{posted.pk}",
    ).exists()
    assert CashTransaction.objects.filter(reverses_id=original_txn_id).exists()
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("5")


@pytest.mark.django_db
def test_br36_repeated_lines_cannot_return_more_than_sold() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("3"), user=user)
    sale = sales_service.create_draft(user=user)
    (item,) = sales_service.add_item(sale=sale, lot=lot, quantity="1", price="0.00")
    sale = sales_service.post(sale=sale, user=user)

    with pytest.raises(BusinessRuleViolation, match="Количество возврата превышает проданное"):
        sales_service.create_return(
            sale=sale,
            items=[{"sale_item": item, "quantity": "0.600"}] * 2,
            user=user,
        )

    assert not sale.returns.exists()
    assert stock_selectors.lot_balance(lot, warehouse=service_main_warehouse()) == Decimal("2")


@pytest.mark.django_db
def test_br36_partial_returns_reconcile_to_discounted_total() -> None:
    user = UserFactory()
    lot = _receive_lot(quantity=Decimal("3"), user=user)
    sale = sales_service.create_draft(user=user, discount="0.01")
    (item,) = sales_service.add_item(sale=sale, lot=lot, quantity="3", price="0.02")
    sale = sales_service.post(sale=sale, user=user)

    for _ in range(3):
        sales_service.create_return(
            sale=sale,
            items=[{"sale_item": item, "quantity": "1"}],
            user=user,
        )

    assert sale.returns.count() == 3
    assert [
        sale_selectors.sale_return_amount(sale_return=row) for row in sale.returns.order_by("pk")
    ] == [Decimal("0.02"), Decimal("0.01"), Decimal("0.02")]
    assert cash_service.balance() == Decimal("0.00")
    assert sorted(
        Payment.objects.filter(sale=sale, kind=PaymentKind.REFUND).values_list(
            "amount",
            flat=True,
        )
    ) == [Decimal("0.01"), Decimal("0.02"), Decimal("0.02")]


@pytest.mark.django_db
def test_br04_fifo_accounts_for_same_draft_only() -> None:
    user = UserFactory()
    part = PartFactory()
    older = _receive_lot(part=part, quantity=Decimal("2"), user=user)
    newer = _receive_lot(part=part, quantity=Decimal("1"), user=user)
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=older, quantity="1.5")
    rows = sales_service.add_item(sale=sale, part=part, quantity="1.5")
    assert [(row.lot_id, row.quantity) for row in rows] == [
        (older.pk, Decimal("0.5")),
        (newer.pk, Decimal("1")),
    ]
    with pytest.raises(stock_service.InsufficientStock) as exc:
        sales_service.add_item(sale=sale, part=part, quantity="0.001")
    assert exc.value.code == "insufficient_stock"
    other = sales_service.create_draft(user=user)
    assert sales_service.add_item(sale=other, part=part, quantity="2")[0].lot_id == older.pk
    sales_service.post(sale=sale, user=user)
    assert stock_selectors.lot_balance(older) == stock_selectors.lot_balance(newer) == 0
    with pytest.raises(stock_service.InsufficientStock):
        sales_service.post(sale=other, user=user)
    assert Payment.objects.count() == 1


@pytest.mark.django_db
def test_br04_manual_selection_is_atomic_and_respects_part() -> None:
    user = UserFactory()
    lot = _receive_lot(user=user)
    other = _receive_lot(user=user)
    sale = sales_service.create_draft(user=user)
    with pytest.raises(BusinessRuleViolation) as exc:
        sales_service.add_item(
            sale=sale,
            part=lot.part,
            quantity="2",
            selection={lot.pk: Decimal("1"), other.pk: Decimal("1")},
        )
    assert exc.value.code == "sale_lot_mismatch"
    assert not sale.items.exists()
