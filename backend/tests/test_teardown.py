from __future__ import annotations

from decimal import Decimal

import pytest

from apps.common.exceptions import BusinessRuleViolation
from apps.loaners.models import LoanerItemState
from apps.loaners.services import repairs as repairs_service
from apps.trade import selectors as trade_selectors
from apps.trade.models import TeardownStatus
from apps.trade.services import sales as sales_service
from apps.trade.services import teardown as teardown_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.trade.services.purchases import create_draft as create_purchase
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import (
    LotCondition,
    LotSource,
    MovementKind,
    StockLot,
    StockMovement,
    StorageLocationKind,
)
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.storage_locations import system_location
from tests.factories import (
    LoanerItemFactory,
    PartFactory,
    SupplierFactory,
    UserFactory,
    WorkTypeFactory,
    service_main_warehouse,
)


def _buy_donor(
    *,
    user,
    unit_cost: str = "100.00",
    quantity: str = "1",
    part=None,
) -> StockLot:
    part = part or PartFactory()
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=part,
                condition=LotCondition.USED,
                quantity=quantity,
                unit_cost=unit_cost,
                sale_price=None,
            )
        ],
    )
    posted = post_purchase(purchase=purchase, user=user)
    lot = posted.items.get().lot
    assert lot is not None
    return lot


@pytest.mark.django_db
def test_br37_allocated_cost_sums_to_source_cost_with_rounding_remainder() -> None:
    """Сумма allocated_cost == source_cost; остаток округления — на max estimate (BR-37)."""
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="100.00")
    main = service_main_warehouse()
    assert stock_selectors.lot_balance(donor, warehouse=main, owner=None) == Decimal("1")

    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    assert teardown.source_cost == Decimal("100.00")

    # 100 / 3 → 33.33×3 = 99.99; +0.01 на позицию с наибольшей оценкой
    # (при равенстве оценок — больший pk).
    i1 = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="10.00"
    )
    i2 = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="10.00"
    )
    i3 = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="10.00"
    )

    preview = teardown_service.preview_allocation(teardown=teardown)
    assert sum((line.allocated_cost for line in preview), Decimal("0")) == Decimal("100.00")
    by_id = {line.item_id: line for line in preview}
    assert by_id[i1.pk].allocated_cost == Decimal("33.33")
    assert by_id[i2.pk].allocated_cost == Decimal("33.33")
    assert by_id[i3.pk].allocated_cost == Decimal("33.34")

    posted = teardown_service.post(teardown=teardown, user=user)
    items = list(posted.items.order_by("id"))
    total = sum((item.allocated_cost for item in items), Decimal("0"))
    assert total == Decimal("100.00")
    assert total == posted.source_cost


@pytest.mark.django_db
def test_br37_remainder_goes_to_highest_estimate() -> None:
    """Остаток округления — на позицию с наибольшей оценкой, даже при меньшем pk (BR-37)."""
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="1.00")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    # 1.00 × (10,1,1)/12 → 0.83 + 0.08 + 0.08 = 0.99; +0.01 → на оценку 10.
    high = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="10.00"
    )
    low_a = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="1.00"
    )
    low_b = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="1.00"
    )

    lines = teardown_service.preview_allocation(teardown=teardown)
    by_id = {line.item_id: line for line in lines}
    assert sum((line.allocated_cost for line in lines), Decimal("0")) == Decimal("1.00")
    assert by_id[high.pk].allocated_cost == Decimal("0.84")
    assert by_id[low_a.pk].allocated_cost == Decimal("0.08")
    assert by_id[low_b.pk].allocated_cost == Decimal("0.08")
    assert high.pk < low_a.pk < low_b.pk


@pytest.mark.django_db
def test_br38_donor_lot_balance_zero_after_post() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    donor = _buy_donor(user=user, unit_cost="80.00")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="80.00"
    )
    teardown_service.post(teardown=teardown, user=user)

    assert stock_selectors.lot_balance(donor, warehouse=main, owner=None) == Decimal("0")
    assert StockMovement.objects.filter(
        lot=donor,
        kind=MovementKind.TEARDOWN_OUT,
        document_ref=f"teardown:{teardown.pk}",
    ).exists()


@pytest.mark.django_db
def test_br38_loaner_written_off_after_post() -> None:
    user = UserFactory()
    loaner = LoanerItemFactory(
        state=LoanerItemState.IN_FUND,
        acquired_cost=Decimal("2000.00"),
        invested_cost=Decimal("500.00"),
    )
    teardown = teardown_service.create_draft(user=user, source_loaner_item=loaner)
    assert teardown.source_cost == Decimal("2500.00")
    teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="2500.00"
    )
    teardown_service.post(teardown=teardown, user=user)

    loaner.refresh_from_db()
    assert loaner.state == LoanerItemState.WRITTEN_OFF


@pytest.mark.django_db
def test_br03_result_lot_unit_cost_immutable_after_post() -> None:
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="90.00")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="90.00"
    )
    teardown_service.post(teardown=teardown, user=user)
    item.refresh_from_db()
    lot = item.lot
    assert lot is not None
    assert lot.unit_cost == Decimal("90.00")
    assert lot.source == LotSource.TEARDOWN
    assert lot.condition == LotCondition.USED
    assert lot.source_ref == f"teardown:{teardown.pk}"

    original = lot.unit_cost
    stock_service.issue(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=Decimal("1"),
        kind=MovementKind.WRITE_OFF,
        document_ref="writeoff:br03",
        user=user,
        comment="проверка BR-03",
    )
    lot.refresh_from_db()
    assert lot.unit_cost == original
    assert StockLot.objects.get(pk=lot.pk).unit_cost == Decimal("90.00")


@pytest.mark.django_db
def test_void_forbidden_when_harvested_lot_consumed() -> None:
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="50.00")
    part = PartFactory(sale_price="120.00")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=teardown, part=part, quantity="1", estimated_value="50.00"
    )
    teardown_service.post(teardown=teardown, user=user)
    item.refresh_from_db()

    warehouse = service_main_warehouse()
    stock_service.release_quarantine(
        lot=item.lot,
        location=system_location(warehouse, StorageLocationKind.QUARANTINE),
        target=system_location(warehouse),
        quantity="1",
        owner=None,
        user=user,
        document_ref="quarantine_release:test",
        comment="Подтверждён допуск",
    )
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=item.lot, quantity=Decimal("1"), price="120.00")
    sales_service.post(sale=sale, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        teardown_service.void(teardown=teardown, user=user, reason="ошибка")

    assert exc.value.code == "teardown_lot_consumed"
    teardown.refresh_from_db()
    assert teardown.status == TeardownStatus.POSTED


@pytest.mark.django_db
def test_zero_estimate_write_off_without_cost_in_lot() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    donor = _buy_donor(user=user, unit_cost="70.00")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    good = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="70.00"
    )
    scrap = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="0.00"
    )
    teardown_service.post(teardown=teardown, user=user)

    good.refresh_from_db()
    scrap.refresh_from_db()
    assert good.allocated_cost == Decimal("70.00")
    assert scrap.allocated_cost == Decimal("0.00")
    assert scrap.lot is not None
    assert scrap.lot.unit_cost == Decimal("0.00")
    assert stock_selectors.lot_balance(scrap.lot, warehouse=main, owner=None) == Decimal("0")
    receipt = StockMovement.objects.get(lot=scrap.lot, kind=MovementKind.TEARDOWN_IN)
    assert StockMovement.objects.filter(
        lot=scrap.lot,
        location=receipt.location,
        kind=MovementKind.WRITE_OFF,
        document_ref=f"teardown:{teardown.pk}",
    ).exists()


@pytest.mark.django_db
def test_end_to_end_purchase_teardown_sale_margin() -> None:
    """Покупка донора → разборка → продажа снятой → маржа."""
    user = UserFactory()
    donor_part = PartFactory()
    harvest_part = PartFactory(sale_price="200.00")
    donor = _buy_donor(user=user, unit_cost="100.00", part=donor_part)

    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=teardown, part=harvest_part, quantity="1", estimated_value="100.00"
    )
    teardown_service.post(teardown=teardown, user=user)
    item.refresh_from_db()
    assert item.lot is not None
    assert item.lot.unit_cost == Decimal("100.00")
    assert item.lot.source_ref == f"teardown:{teardown.pk}"

    warehouse = service_main_warehouse()
    stock_service.release_quarantine(
        lot=item.lot,
        location=system_location(warehouse, StorageLocationKind.QUARANTINE),
        target=system_location(warehouse),
        quantity="1",
        owner=None,
        user=user,
        document_ref="quarantine_release:test",
        comment="Подтверждён допуск",
    )
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=item.lot, quantity=Decimal("1"), price="200.00")
    posted_sale = sales_service.post(sale=sale, user=user)

    totals = trade_selectors.sale_totals(sale=posted_sale)
    assert totals.total == Decimal("200.00")
    assert totals.cost_total == Decimal("100.00")
    assert totals.margin == Decimal("100.00")


@pytest.mark.django_db
def test_void_restores_donor_when_lots_intact() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    donor = _buy_donor(user=user, unit_cost="40.00")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=teardown, part=PartFactory(), quantity="1", estimated_value="40.00"
    )
    teardown_service.post(teardown=teardown, user=user)
    item.refresh_from_db()
    assert stock_selectors.lot_balance(donor, warehouse=main, owner=None) == Decimal("0")
    assert stock_selectors.lot_balance(item.lot, warehouse=main, owner=None) == Decimal("1")

    voided = teardown_service.void(teardown=teardown, user=user, reason="ошибка кладовщика")
    assert voided.status == TeardownStatus.VOIDED
    assert stock_selectors.lot_balance(donor, warehouse=main, owner=None) == Decimal("1")
    assert stock_selectors.lot_balance(item.lot, warehouse=main, owner=None) == Decimal("0")


@pytest.mark.django_db
def test_search_teardowns_filters_by_source_and_status() -> None:
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="10.00")
    other = _buy_donor(user=user, unit_cost="20.00")
    t1 = teardown_service.create_draft(user=user, source_lot=donor)
    teardown_service.create_draft(user=user, source_lot=other)

    qs = trade_selectors.search_teardowns(
        source_lot_id=donor.pk,
        status=TeardownStatus.DRAFT,
    )
    assert list(qs) == [t1]


@pytest.mark.django_db
def test_small_donor_cost_never_gives_negative_allocations():
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="0.02")
    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    for _ in range(4):
        teardown_service.add_item(
            teardown=teardown, part=PartFactory(), quantity="1", estimated_value="1.00"
        )
    lines = teardown_service.preview_allocation(teardown=teardown)
    assert all(line.allocated_cost >= 0 and line.unit_cost >= 0 for line in lines)
    assert sum(line.allocated_cost for line in lines) == Decimal("0.02")
    posted = teardown_service.post(teardown=teardown, user=user)
    assert sum(row.lot.unit_cost for row in posted.items.all()) == Decimal("0.02")


@pytest.mark.django_db
def test_void_teardown_preserves_open_loaner_repair():
    user = UserFactory()
    item = LoanerItemFactory()
    repairs_service.create_draft(item=item, user=user)
    draft = teardown_service.create_draft(user=user, source_loaner_item=item)
    teardown_service.add_item(
        teardown=draft, part=PartFactory(), quantity="1", estimated_value="1.00"
    )
    teardown_service.post(teardown=draft, user=user)
    teardown_service.void(teardown=draft, user=user, reason="Ошибка выбора")
    item.refresh_from_db()
    assert item.state == LoanerItemState.REPAIRING


@pytest.mark.django_db
def test_teardown_rechecks_invested_cost_before_posting():
    user = UserFactory()
    item = LoanerItemFactory()
    draft = teardown_service.create_draft(user=user, source_loaner_item=item)
    teardown_service.add_item(
        teardown=draft, part=PartFactory(), quantity="1", estimated_value="1.00"
    )
    repair = repairs_service.create_draft(item=item, user=user)
    repairs_service.add_work(repair=repair, work_type=WorkTypeFactory(price="10.00"))
    repairs_service.post(repair=repair, user=user)
    with pytest.raises(BusinessRuleViolation) as err:
        teardown_service.post(teardown=draft, user=user)
    assert err.value.code == "teardown_source_cost_changed"
    assert not draft.items.filter(lot__isnull=False).exists()
    fresh = teardown_service.create_draft(user=user, source_loaner_item=item)
    assert fresh.source_cost == draft.source_cost + Decimal("10")


@pytest.mark.django_db
def test_entire_donor_value_is_allocated_and_void_restores_full_balance() -> None:
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="17.25", quantity="3")
    main = service_main_warehouse()
    draft = teardown_service.create_draft(user=user, source_lot=donor)
    assert draft.source_cost == Decimal("51.75")
    row = teardown_service.add_item(
        teardown=draft, part=PartFactory(), quantity="1", estimated_value="5.00"
    )
    posted = teardown_service.post(teardown=draft, user=user)
    row.refresh_from_db()
    assert row.allocated_cost == row.lot.unit_cost == Decimal("51.75")
    assert stock_selectors.lot_balance(donor, warehouse=main, owner=None) == 0
    teardown_service.void(teardown=posted, user=user, reason="Проверка отмены")
    assert stock_selectors.lot_balance(donor, warehouse=main, owner=None) == 3
    assert stock_selectors.lot_balance(row.lot, warehouse=main, owner=None) == 0


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("cost", "qty"), [("100.00", "3"), ("100.00", "6"), ("1.00", "300"), ("100.00", "1.5")]
)
def test_br37_inexact_unit_cost_keeps_draft_and_stock_intact(cost: str, qty: str) -> None:
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost=cost)
    draft = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=draft, part=PartFactory(), quantity=qty, estimated_value="1.00"
    )
    before = StockMovement.objects.count()
    with pytest.raises(BusinessRuleViolation) as err:
        teardown_service.post(teardown=draft, user=user)
    assert err.value.code == "teardown_unit_cost_mismatch"
    draft.refresh_from_db()
    item.refresh_from_db()
    assert draft.status == TeardownStatus.DRAFT and item.lot_id is None
    assert StockMovement.objects.count() == before
    assert stock_selectors.lot_balance(donor) == Decimal("1")


@pytest.mark.django_db
@pytest.mark.parametrize("qty", ["4", "2.5"])
def test_br37_exact_lot_value_after_sale(qty: str) -> None:
    user = UserFactory()
    donor = _buy_donor(user=user, unit_cost="100.00")
    draft = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=draft, part=PartFactory(), quantity=qty, estimated_value="100.00"
    )
    teardown_service.post(teardown=draft, user=user)
    item.refresh_from_db()
    main = service_main_warehouse()
    stock_service.release_quarantine(
        lot=item.lot,
        location=system_location(main, StorageLocationKind.QUARANTINE),
        target=system_location(main),
        quantity=qty,
        owner=None,
        user=user,
        document_ref="quarantine_release:test",
        comment="Подтверждён допуск",
    )
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=item.lot, quantity=Decimal(qty), price="50.00")
    totals = trade_selectors.sale_totals(sale=sales_service.post(sale=sale, user=user))
    assert totals.cost_total == item.allocated_cost == draft.source_cost
    assert totals.margin == Decimal(qty) * Decimal("50.00") - draft.source_cost
