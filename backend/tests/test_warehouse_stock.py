from __future__ import annotations

import threading
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection, transaction
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import (
    InventoryStatus,
    LotCondition,
    LotSource,
    MovementKind,
    StockLot,
    StockMovement,
)
from apps.warehouse.services import inventory as inventory_service
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.stock import InsufficientStock
from tests.factories import ClientFactory, PartFactory, UserFactory
from tests.factories.warehouse import (
    exchange_fund_warehouse,
    service_main_warehouse,
)


def _receive_new(
    *,
    part=None,
    quantity: Decimal = Decimal("10"),
    unit_cost: Decimal | str = "100.00",
    warehouse=None,
    owner=None,
    condition: str = LotCondition.NEW,
    received_at=None,
    user=None,
) -> StockLot:
    wh = warehouse or service_main_warehouse()
    usr = user or UserFactory()
    lot = stock_service.create_lot(
        part=part or PartFactory(),
        condition=condition,
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:test",
        received_at=received_at,
    )
    stock_service.receive(
        lot=lot,
        warehouse=wh,
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:test",
        user=usr,
        owner=owner,
    )
    return lot


@pytest.mark.django_db
def test_br01_balance_is_sum_of_movements_by_slices() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    other = exchange_fund_warehouse()
    client = ClientFactory()
    lot = _receive_new(quantity=Decimal("10"), warehouse=main, user=user)

    stock_service.move(
        lot=lot,
        from_warehouse=main,
        to_warehouse=other,
        quantity=Decimal("3"),
        owner=None,
        document_ref="transfer:1",
        user=user,
    )
    stock_service.change_owner(
        lot=lot,
        warehouse=main,
        quantity=Decimal("2"),
        owner=None,
        new_owner=client,
        document_ref="owner:1",
        user=user,
    )

    assert stock_selectors.lot_balance(lot) == Decimal("10")
    assert stock_selectors.lot_balance(lot, warehouse=main) == Decimal("7")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("5")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=client) == Decimal("2")
    assert stock_selectors.lot_balance(lot, warehouse=other, owner=None) == Decimal("3")
    assert StockLot._meta.get_field("part")  # sanity: no quantity field on lot
    field_names = {f.name for f in StockLot._meta.get_fields()}
    assert "quantity" not in field_names
    assert "balance" not in field_names
    assert "warehouse" not in field_names


@pytest.mark.django_db
def test_br02_issue_beyond_balance_raises_insufficient_stock() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("2"), warehouse=main, user=user)

    with pytest.raises(InsufficientStock) as exc:
        stock_service.issue(
            lot=lot,
            warehouse=main,
            quantity=Decimal("3"),
            kind=MovementKind.ORDER_OUT,
            document_ref="order:1",
            user=user,
        )

    assert exc.value.code == "insufficient_stock"
    assert exc.value.rule == "BR-02"
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("2")


@pytest.mark.django_db
def test_br05_move_creates_paired_movements_zero_sum() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    target = exchange_fund_warehouse()
    lot = _receive_new(quantity=Decimal("5"), warehouse=main, user=user)

    movements = stock_service.move(
        lot=lot,
        from_warehouse=main,
        to_warehouse=target,
        quantity=Decimal("4"),
        owner=None,
        document_ref="transfer:42",
        user=user,
    )

    assert len(movements) == 2
    assert {m.kind for m in movements} == {
        MovementKind.TRANSFER_OUT,
        MovementKind.TRANSFER_IN,
    }
    assert movements[0].document_ref == movements[1].document_ref == "transfer:42"
    assert sum(m.quantity for m in movements) == Decimal("0")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("1")
    assert stock_selectors.lot_balance(lot, warehouse=target, owner=None) == Decimal("4")


@pytest.mark.django_db
def test_br06_change_owner_keeps_warehouse() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    client = ClientFactory()
    lot = _receive_new(quantity=Decimal("5"), warehouse=main, user=user)

    movements = stock_service.change_owner(
        lot=lot,
        warehouse=main,
        quantity=Decimal("5"),
        owner=None,
        new_owner=client,
        document_ref="owner:7",
        user=user,
    )

    assert all(m.warehouse_id == main.pk for m in movements)
    assert sum(m.quantity for m in movements) == Decimal("0")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("0")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=client) == Decimal("5")


@pytest.mark.django_db
def test_br08_owner_independent_of_warehouse() -> None:
    """Деталь клиента на складе сервиса остаётся его собственностью (BR-08)."""
    user = UserFactory()
    main = service_main_warehouse()
    client = ClientFactory()
    lot = _receive_new(
        quantity=Decimal("1"),
        warehouse=main,
        owner=client,
        unit_cost="0.00",
        user=user,
    )
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=client) == Decimal("1")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("0")


@pytest.mark.django_db
def test_br04_fifo_takes_earliest_lot_then_splits() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    part = PartFactory()
    t0 = timezone.now() - timedelta(days=2)
    t1 = timezone.now() - timedelta(days=1)

    early = _receive_new(
        part=part,
        quantity=Decimal("3"),
        warehouse=main,
        received_at=t0,
        unit_cost="10.00",
        user=user,
    )
    late = _receive_new(
        part=part,
        quantity=Decimal("5"),
        warehouse=main,
        received_at=t1,
        unit_cost="20.00",
        user=user,
    )

    allocations = stock_service.pick_lots_fifo(
        part=part,
        warehouse=main,
        quantity=Decimal("4"),
    )

    assert len(allocations) == 2
    assert allocations[0].lot.pk == early.pk
    assert allocations[0].quantity == Decimal("3")
    assert allocations[1].lot.pk == late.pk
    assert allocations[1].quantity == Decimal("1")


@pytest.mark.django_db
def test_br04_fifo_condition_filter_skips_used() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    part = PartFactory()
    t0 = timezone.now() - timedelta(days=2)

    _receive_new(
        part=part,
        quantity=Decimal("10"),
        warehouse=main,
        condition=LotCondition.USED,
        received_at=t0,
        user=user,
    )
    new_lot = _receive_new(
        part=part,
        quantity=Decimal("2"),
        warehouse=main,
        condition=LotCondition.NEW,
        user=user,
    )

    allocations = stock_service.pick_lots_fifo(
        part=part,
        warehouse=main,
        quantity=Decimal("2"),
        condition=LotCondition.NEW,
    )

    assert len(allocations) == 1
    assert allocations[0].lot.pk == new_lot.pk


@pytest.mark.django_db
def test_br12_stock_value_excludes_consignment() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    client = ClientFactory()

    _receive_new(quantity=Decimal("2"), unit_cost="50.00", warehouse=main, user=user)
    _receive_new(
        quantity=Decimal("4"),
        unit_cost="100.00",
        warehouse=main,
        owner=client,
        user=user,
    )

    # Только сервисные: 2 × 50 = 100; давальческие не входят (BR-12).
    assert stock_selectors.stock_value(warehouse=main) == Decimal("100.00")


@pytest.mark.django_db
def test_inventory_apply_creates_adjust_movements() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("10"), warehouse=main, user=user)

    inv = inventory_service.create_draft(warehouse=main, user=user)
    inventory_service.set_item(
        inventory=inv,
        lot=lot,
        actual_quantity=Decimal("7"),
        owner=None,
    )
    posted = inventory_service.apply(inventory=inv, user=user)

    assert posted.status == InventoryStatus.POSTED
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("7")
    adjusts = StockMovement.objects.filter(
        lot=lot,
        kind=MovementKind.INVENTORY_ADJUST,
        document_ref=f"inventory:{inv.pk}",
    )
    assert adjusts.count() == 1
    assert adjusts.get().quantity == Decimal("-3")


@pytest.mark.django_db
def test_br07_zero_balance_keeps_lot() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)

    stock_service.write_off(
        lot=lot,
        warehouse=main,
        quantity=Decimal("1"),
        reason="Брак",
        document_ref="writeoff:1",
        user=user,
    )

    assert stock_selectors.lot_balance(lot) == Decimal("0")
    assert StockLot.objects.filter(pk=lot.pk).exists()
    history = stock_selectors.movement_history(lot=lot)
    assert history.count() == 2


@pytest.mark.django_db(transaction=True)
def test_br02_concurrent_issue_does_not_go_negative() -> None:
    """Две параллельные попытки списать одну единицу: остаток не уходит в минус."""
    import time

    from django.db import OperationalError

    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)
    results: list[str] = []
    barrier = threading.Barrier(2)

    def _enable_busy_timeout() -> None:
        if connection.vendor != "sqlite":
            return
        # SQLite без таймаута сразу отдаёт OperationalError вместо ожидания блокировки.
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA busy_timeout=5000")

    def try_issue() -> None:
        try:
            _enable_busy_timeout()
            barrier.wait(timeout=5)
            for _attempt in range(20):
                try:
                    with transaction.atomic():
                        stock_service.issue(
                            lot=lot,
                            warehouse=main,
                            quantity=Decimal("1"),
                            kind=MovementKind.ORDER_OUT,
                            document_ref="order:concurrent",
                            user=user,
                        )
                    results.append("ok")
                    return
                except InsufficientStock:
                    results.append("insufficient")
                    return
                except OperationalError:
                    time.sleep(0.05)
            results.append("error:OperationalError")
        except Exception as exc:  # noqa: BLE001 — фиксируем исход гонки
            results.append(f"error:{type(exc).__name__}")
        finally:
            connection.close()

    threads = [threading.Thread(target=try_issue) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    balance = stock_selectors.lot_balance(lot, warehouse=main, owner=None)
    # Инвариант BR-02: параллельные списания не уводят остаток ниже нуля.
    assert balance == Decimal("0")
    assert results.count("ok") == 1
    assert len(results) == 2
    # На SQLite второй поток после retry обычно получает insufficient_stock;
    # допустим и исчерпание busy_timeout — главное, что ok ровно один.
    assert set(results) <= {"ok", "insufficient", "error:OperationalError"}


@pytest.mark.django_db
def test_write_off_requires_reason() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.write_off(
            lot=lot,
            warehouse=main,
            quantity=Decimal("1"),
            reason="  ",
            document_ref="writeoff:2",
            user=user,
        )
    assert exc.value.code == "write_off_reason_required"


@pytest.mark.django_db
def test_stock_by_part_only_below_min() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    low = PartFactory(min_stock=Decimal("5"))
    high = PartFactory(min_stock=Decimal("1"))
    _receive_new(part=low, quantity=Decimal("2"), warehouse=main, user=user)
    _receive_new(part=high, quantity=Decimal("10"), warehouse=main, user=user)

    rows = stock_selectors.stock_by_part(warehouse=main, owner=None, only_below_min=True)
    assert [r.part.pk for r in rows] == [low.pk]


@pytest.mark.django_db
def test_posted_inventory_immutable() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)
    inv = inventory_service.create_draft(warehouse=main, user=user)
    inventory_service.set_item(inventory=inv, lot=lot, actual_quantity=Decimal("1"))
    inventory_service.apply(inventory=inv, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        inventory_service.set_item(inventory=inv, lot=lot, actual_quantity=Decimal("0"))
    assert exc.value.code == "inventory_not_draft"


@pytest.mark.django_db
def test_br03_negative_unit_cost_rejected() -> None:
    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.create_lot(
            part=PartFactory(),
            condition=LotCondition.NEW,
            unit_cost="-1.00",
            source=LotSource.PURCHASE,
        )
    assert exc.value.code == "negative_unit_cost"
    assert exc.value.rule == "BR-03"


@pytest.mark.django_db
def test_create_lot_rejects_invalid_condition_and_source() -> None:
    part = PartFactory()
    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.create_lot(
            part=part,
            condition="broken",
            unit_cost="1.00",
            source=LotSource.PURCHASE,
        )
    assert exc.value.code == "invalid_lot_condition"

    with pytest.raises(BusinessRuleViolation) as exc2:
        stock_service.create_lot(
            part=part,
            condition=LotCondition.NEW,
            unit_cost="1.00",
            source="unknown",
        )
    assert exc2.value.code == "invalid_lot_source"


@pytest.mark.django_db
def test_create_lot_with_sale_price_and_existing_barcode_path() -> None:
    lot = stock_service.create_lot(
        part=PartFactory(),
        condition=LotCondition.NEW,
        unit_cost="10.00",
        sale_price="15.00",
        source=LotSource.PURCHASE,
    )
    assert lot.sale_price == Decimal("15.00")
    assert lot.barcode.startswith("2")
    # Повторный assign не меняет уже выданный штрихкод.
    stock_service._assign_barcode(lot)  # noqa: SLF001
    assert StockLot.objects.get(pk=lot.pk).barcode == lot.barcode


@pytest.mark.django_db
def test_non_positive_quantity_and_invalid_kind() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.issue(
            lot=lot,
            warehouse=main,
            quantity=Decimal("0"),
            kind=MovementKind.ORDER_OUT,
            document_ref="order:0",
            user=user,
        )
    assert exc.value.code == "non_positive_quantity"

    with pytest.raises(BusinessRuleViolation) as exc2:
        stock_service.receive(
            lot=lot,
            warehouse=main,
            quantity=Decimal("1"),
            kind="not_a_kind",
            document_ref="x:1",
            user=user,
        )
    assert exc2.value.code == "invalid_movement_kind"

    with pytest.raises(BusinessRuleViolation) as exc3:
        stock_service.issue(
            lot=lot,
            warehouse=main,
            quantity=Decimal("1"),
            kind="not_a_kind",
            document_ref="x:2",
            user=user,
        )
    assert exc3.value.code == "invalid_movement_kind"


@pytest.mark.django_db
def test_br05_move_same_warehouse_and_insufficient() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.move(
            lot=lot,
            from_warehouse=main,
            to_warehouse=main,
            quantity=Decimal("1"),
            owner=None,
            document_ref="transfer:same",
            user=user,
        )
    assert exc.value.code == "same_warehouse"

    with pytest.raises(InsufficientStock):
        stock_service.move(
            lot=lot,
            from_warehouse=main,
            to_warehouse=exchange_fund_warehouse(),
            quantity=Decimal("5"),
            owner=None,
            document_ref="transfer:over",
            user=user,
        )


@pytest.mark.django_db
def test_br06_change_owner_same_and_insufficient() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    client = ClientFactory()
    lot = _receive_new(quantity=Decimal("1"), warehouse=main, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.change_owner(
            lot=lot,
            warehouse=main,
            quantity=Decimal("1"),
            owner=None,
            new_owner=None,
            document_ref="owner:same",
            user=user,
        )
    assert exc.value.code == "same_owner"

    with pytest.raises(InsufficientStock):
        stock_service.change_owner(
            lot=lot,
            warehouse=main,
            quantity=Decimal("9"),
            owner=None,
            new_owner=client,
            document_ref="owner:over",
            user=user,
        )


@pytest.mark.django_db
def test_br04_fifo_insufficient_and_invalid_condition() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    part = PartFactory()
    _receive_new(part=part, quantity=Decimal("1"), warehouse=main, user=user)

    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.pick_lots_fifo(
            part=part,
            warehouse=main,
            quantity=Decimal("1"),
            condition="nope",
        )
    assert exc.value.code == "invalid_lot_condition"

    with pytest.raises(InsufficientStock):
        stock_service.pick_lots_fifo(
            part=part,
            warehouse=main,
            quantity=Decimal("5"),
        )


@pytest.mark.django_db
def test_inventory_surplus_and_empty_and_negative_actual() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    lot = _receive_new(quantity=Decimal("2"), warehouse=main, user=user)

    inv = inventory_service.create_draft(warehouse=main, user=user)
    with pytest.raises(BusinessRuleViolation) as exc:
        inventory_service.apply(inventory=inv, user=user)
    assert exc.value.code == "inventory_empty"

    with pytest.raises(BusinessRuleViolation) as exc2:
        inventory_service.set_item(
            inventory=inv,
            lot=lot,
            actual_quantity=Decimal("-1"),
        )
    assert exc2.value.code == "negative_quantity"

    inventory_service.set_item(inventory=inv, lot=lot, actual_quantity=Decimal("5"))
    inventory_service.apply(inventory=inv, user=user)
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("5")
    assert StockMovement.objects.filter(
        kind=MovementKind.INVENTORY_ADJUST,
        quantity=Decimal("3"),
    ).exists()


@pytest.mark.django_db
def test_movement_history_filters_and_stock_by_part_owner_client() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    client = ClientFactory()
    part = PartFactory()
    lot = _receive_new(
        part=part,
        quantity=Decimal("3"),
        warehouse=main,
        owner=client,
        user=user,
    )
    rows = stock_selectors.stock_by_part(warehouse=main, owner=client)
    assert len(rows) == 1
    assert rows[0].quantity == Decimal("3")
    assert rows[0].available_quantity == Decimal("3")

    stock_service.issue(
        lot=lot,
        warehouse=main,
        quantity=Decimal("1"),
        kind=MovementKind.ORDER_OUT,
        document_ref="order:consign",
        user=user,
        owner=client,
    )
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=client) == Decimal("2")

    history = stock_selectors.movement_history(part=part)
    assert history.filter(lot=lot).count() == 2
    start = timezone.now() - timedelta(days=1)
    end = timezone.now() + timedelta(days=1)
    assert stock_selectors.movement_history(lot=lot, period=(start, end)).count() == 2


@pytest.mark.django_db
def test_br04_fifo_skips_empty_lots_and_stops_when_filled() -> None:
    user = UserFactory()
    main = service_main_warehouse()
    part = PartFactory()
    empty = stock_service.create_lot(
        part=part,
        condition=LotCondition.NEW,
        unit_cost="1.00",
        source=LotSource.PURCHASE,
        received_at=timezone.now() - timedelta(days=3),
    )
    first = _receive_new(
        part=part,
        quantity=Decimal("2"),
        warehouse=main,
        received_at=timezone.now() - timedelta(days=2),
        user=user,
    )
    second = _receive_new(
        part=part,
        quantity=Decimal("2"),
        warehouse=main,
        received_at=timezone.now() - timedelta(days=1),
        user=user,
    )
    _receive_new(
        part=part,
        quantity=Decimal("5"),
        warehouse=main,
        user=user,
    )

    allocations = stock_service.pick_lots_fifo(
        part=part,
        warehouse=main,
        quantity=Decimal("4"),
    )
    assert empty.pk not in {a.lot.pk for a in allocations}
    assert [a.lot.pk for a in allocations] == [first.pk, second.pk]
    assert sum(a.quantity for a in allocations) == Decimal("4")


@pytest.mark.django_db
def test_opening_receive_creates_lot_without_cash() -> None:
    """Ввод остатков: партия opening + opening_in, без закупки и кассы."""
    from apps.finance.models import CashTransaction

    user = UserFactory()
    part = PartFactory()
    main = service_main_warehouse()
    before = CashTransaction.objects.count()

    lot, movement = stock_service.receive_opening(
        part=part,
        warehouse=main,
        quantity=Decimal("3"),
        unit_cost=Decimal("150.00"),
        document_ref="opening:test1",
        user=user,
        comment="Начальные остатки",
    )

    assert lot.source == LotSource.OPENING
    assert lot.unit_cost == Decimal("150.00")
    assert movement.kind == MovementKind.OPENING_IN
    assert movement.quantity == Decimal("3")
    assert stock_selectors.lot_balance(lot, warehouse=main) == Decimal("3")
    assert CashTransaction.objects.count() == before


@pytest.mark.django_db
def test_opening_receive_rejects_client_warehouse() -> None:
    from apps.clients.models import Warehouse, WarehouseKind

    user = UserFactory()
    part = PartFactory()
    client = ClientFactory()
    client_wh = Warehouse.objects.create(
        kind=WarehouseKind.CLIENT,
        client=client,
        name="Склад клиента тест",
        code=f"CL-{client.pk}",
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        stock_service.receive_opening(
            part=part,
            warehouse=client_wh,
            quantity=Decimal("1"),
            unit_cost=Decimal("0.00"),
            document_ref="opening:bad",
            user=user,
        )

    assert exc.value.code == "opening_client_warehouse"
