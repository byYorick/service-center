from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

import pytest
from django.db import connection, connections
from rest_framework.test import APIClient

from apps.common.exceptions import BusinessRuleViolation
from apps.orders.models import OrderPart, OrderStatus
from apps.orders.services import orders, parts, requirements
from apps.trade.services import sales
from apps.warehouse import selectors
from apps.warehouse.models import MovementKind, StockMovement, StockReservation, StorageLocationKind
from apps.warehouse.services import inventory, stock
from apps.warehouse.services.storage_locations import create_location, system_location
from tests.factories import (
    ClientFactory,
    RepairOrderFactory,
    StockLotFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
    make_technician,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db


def _supply(*, quantity="5", source=None, owner=None):
    lot = StockLotFactory(**({"source": source} if source else {}))
    warehouse = service_main_warehouse()
    location = system_location(warehouse)
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        location=location,
        owner=owner,
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        user=None,
        document_ref="purchase:reserves",
    )
    return lot, warehouse, location


def _need(order, lot, user, quantity="5"):
    return requirements.create_requirement(
        order=order,
        part=lot.part,
        quantity=quantity,
        comment="Диагностика",
        user=user,
    )


def _reserve(need, lot, user, quantity="5"):
    return requirements.reserve_for_requirement(
        requirement=need,
        lot=lot,
        quantity=quantity,
        user=user,
    )[0]


def test_partial_issue_use_undo_return_release_and_finish():
    operator = make_storekeeper()
    lot, warehouse, source = _supply()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    user = make_admin()
    need = _need(order, lot, user)
    reservation = _reserve(need, lot, user, "4")
    assert StockMovement.objects.filter(lot=lot).count() == 1
    assert selectors.lot_balance(lot, warehouse=warehouse) == 5
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 1
    issued = requirements.give_out(
        requirement=need, reservation=reservation, quantity="3", user=operator
    )
    assert issued.issued == 3
    assert issued.reserved == 1
    zone = issued.repair_location
    assert zone.kind == StorageLocationKind.REPAIR
    assert zone.warehouse_id == warehouse.pk
    assert selectors.lot_balance(lot, location=source) == 2
    assert selectors.lot_balance(lot, location=zone) == 3
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 1
    with pytest.raises(BusinessRuleViolation, match="Завершите работу"):
        orders.transition(order=order, to_status=OrderStatus.QUALITY_CHECK, user=user)

    updated, line = requirements.use(
        requirement=need,
        reservation=issued,
        quantity="1",
        user=user,
        price="50.00",
    )
    assert updated.used == 1
    assert line.reservation_id == reservation.pk
    assert line.price == Decimal("50.00") and line.unit_cost == lot.unit_cost
    assert StockMovement.objects.get(kind=MovementKind.ORDER_OUT).location_id == zone.pk
    parts.remove_part(order_part=line, user=user)
    reservation.refresh_from_db()
    assert (reservation.used, reservation.issued) == (0, 3)
    _, final_part = requirements.use(
        requirement=need, reservation=reservation, quantity="1", user=user
    )
    assert final_part.quantity == 1
    requirements.resolve(
        requirement=need,
        reservation=reservation,
        operation="return",
        quantity="2",
        user=operator,
    )
    requirements.resolve(
        requirement=need,
        reservation=reservation,
        operation="release",
        quantity="1",
        user=user,
    )
    reservation.refresh_from_db()
    assert (reservation.reserved, reservation.issued, reservation.used) == (0, 0, 1)
    assert (reservation.returned, reservation.released) == (2, 1)
    assert selectors.lot_balance(lot, location=zone) == 0
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 4
    assert (
        orders.transition(order=order, to_status=OrderStatus.QUALITY_CHECK, user=user).status
        == OrderStatus.QUALITY_CHECK
    )
    with pytest.raises(BusinessRuleViolation, match="этап"):
        parts.remove_part(order_part=final_part, user=user)


def test_reserved_stock_and_repair_zone_are_protected_from_other_operations():
    user = make_admin()
    lot, warehouse, source = _supply(quantity="2")
    order = RepairOrderFactory()
    need = _need(order, lot, user, "2")
    draft = sales.create_draft(user=user)
    sales.add_item(sale=draft, lot=lot, quantity="1")
    reservation = _reserve(need, lot, user, "2")
    assert not selectors.lot_is_sellable(lot=lot)
    target = create_location(
        warehouse=warehouse, code="TARGET19", name="Ячейка", kind="cell", parent=None
    )
    with pytest.raises(stock.InsufficientStock):
        sales.post(sale=draft, user=user)
    with pytest.raises(stock.InsufficientStock):
        stock.move(
            lot=lot,
            from_warehouse=warehouse,
            to_warehouse=warehouse,
            from_location=source,
            to_location=target,
            quantity="1",
            owner=None,
            document_ref="transfer:protected",
            user=user,
        )
    with pytest.raises(stock.InsufficientStock):
        stock.change_owner(
            lot=lot,
            warehouse=warehouse,
            quantity="1",
            owner=None,
            new_owner=ClientFactory(),
            document_ref="client_in:protected",
            user=user,
        )
    count = inventory.create_draft(warehouse=warehouse, user=user)
    inventory.set_item(inventory=count, lot=lot, actual_quantity="1", location=source)
    with pytest.raises(BusinessRuleViolation) as inventory_error:
        inventory.apply(inventory=count, user=user)
    assert inventory_error.value.code == "inventory_below_reserved"
    assert selectors.lot_balance(lot, location=source) == 2
    issued = requirements.give_out(
        requirement=need, reservation=reservation, quantity="1", user=user
    )
    with pytest.raises(BusinessRuleViolation, match="операции выдачи"):
        stock.write_off(
            lot=lot,
            warehouse=warehouse,
            location=issued.repair_location,
            quantity="1",
            document_ref="write_off:protected",
            reason="Брак",
            user=user,
        )
    stock_row = selectors.stock_by_part(warehouse=warehouse, owner=None)[0]
    assert (
        stock_row.quantity,
        stock_row.available_quantity,
        stock_row.reserved_quantity,
        stock_row.issued_quantity,
    ) == (
        2,
        0,
        1,
        1,
    )


def test_cancel_order_releases_reserved_stock_and_blocks_issued():
    user = make_admin()
    lot, warehouse, _ = _supply()
    order = RepairOrderFactory(status=OrderStatus.DIAGNOSTICS)
    need = _need(order, lot, user)
    reservation = _reserve(need, lot, user)
    requirements.give_out(requirement=need, reservation=reservation, quantity="1", user=user)
    with pytest.raises(BusinessRuleViolation, match="верните выданные детали"):
        orders.transition(order=order, to_status=OrderStatus.IRREPARABLE, user=user)
    requirements.resolve(
        requirement=need,
        reservation=reservation,
        operation="quarantine",
        quantity="1",
        user=user,
        reason="Повреждён вывод",
    )
    orders.transition(order=order, to_status=OrderStatus.IRREPARABLE, user=user)
    need.refresh_from_db()
    reservation.refresh_from_db()
    assert need.cancelled_at is not None and need.cancelled_by == user
    assert (
        reservation.reserved,
        reservation.issued,
        reservation.released,
        reservation.scrapped,
    ) == (0, 0, 4, 1)
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 4
    assert (
        selectors.lot_balance(
            lot, location=system_location(warehouse, StorageLocationKind.QUARANTINE)
        )
        == 1
    )
    assert StockMovement.objects.filter(comment="Повреждён вывод").count() == 2


def test_quick_path_rolls_back_reservation_and_moves_on_price_error():
    user = make_admin()
    lot, warehouse, _ = _supply(quantity="1")
    order = RepairOrderFactory()
    need = _need(order, lot, user, "1")
    with pytest.raises(BusinessRuleViolation, match="Сумма не может быть отрицательной"):
        requirements.reserve_and_use(
            requirement=need, lot=lot, quantity="1", user=user, price="-1.00"
        )
    assert StockReservation.objects.count() == 0
    assert StockMovement.objects.count() == 1
    assert OrderPart.objects.filter(order=order).count() == 0
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 1


def test_fifo_excludes_reserved_stock_and_keeps_consignment_owner():
    user = make_admin()
    lot, warehouse, _ = _supply(quantity="1")
    need = _need(RepairOrderFactory(), lot, user, "1")
    _reserve(need, lot, user, "1")
    next_lot = StockLotFactory(part=lot.part)
    stock.receive(
        lot=next_lot,
        warehouse=warehouse,
        kind=MovementKind.PURCHASE_IN,
        quantity="1",
        user=user,
        document_ref="purchase:fifo-next",
    )
    result = stock.pick_lots_fifo(part=lot.part, warehouse=warehouse, quantity="1")
    assert result[0].lot == next_lot
    owner = ClientFactory()
    supplied, warehouse, _ = _supply(quantity="1", source="client", owner=owner)
    foreign = _need(RepairOrderFactory(), supplied, user, "1")
    with pytest.raises(stock.InsufficientStock):
        requirements.reserve_for_requirement(
            requirement=foreign,
            lot=supplied,
            warehouse=warehouse,
            quantity="1",
            user=user,
        )
    order = RepairOrderFactory(client=owner)
    own = _need(order, supplied, user, "1")
    rows = requirements.reserve_and_use(
        requirement=own,
        lot=supplied,
        warehouse=warehouse,
        quantity="1",
        user=user,
        price="999",
    )
    assert rows[0].is_consignment and rows[0].price == 0 and rows[0].unit_cost == 0


def test_http_permissions_and_idempotency():
    master, other = make_technician(), make_technician()
    operator = make_storekeeper()
    lot, _, _ = _supply(quantity="1")
    order = RepairOrderFactory(technician=master)
    api = APIClient()
    endpoint = f"/api/v1/orders/{order.pk}/part-requirements/"
    api.force_authenticate(master)
    result = api.post(endpoint, {"part": lot.part_id, "quantity": "1"}, format="json")
    assert result.status_code == 201, result.data
    detail = endpoint + f"{result.data['id']}/"
    body = {"lot": lot.pk, "quantity": "1"}
    api.force_authenticate(other)
    assert api.post(detail + "reserve/", body, format="json").status_code == 404
    api.force_authenticate(make_receptionist())
    assert api.post(detail + "reserve/", body, format="json").status_code == 403
    api.force_authenticate(master)
    result = api.post(detail + "reserve/", body, format="json", HTTP_IDEMPOTENCY_KEY="reserve-once")
    assert result.status_code == 201, result.data
    retry = api.post(detail + "reserve/", body, format="json", HTTP_IDEMPOTENCY_KEY="reserve-once")
    assert retry.data == result.data
    reservation = detail + f"reservations/{result.data[0]['id']}/"
    assert StockReservation.objects.count() == 1
    assert api.post(reservation + "issue/", {"quantity": "1"}, format="json").status_code == 403
    api.force_authenticate(operator)
    assert api.post(reservation + "issue/", {"quantity": "1"}, format="json").status_code == 200
    api.force_authenticate(master)
    used = api.post(reservation + "use/", {"quantity": "1"}, format="json")
    assert used.status_code == 200, used.data
    assert used.data["part"]["unit_cost"] is None
    assert StockMovement.objects.filter(kind=MovementKind.ORDER_OUT).count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_assigned_masters_cannot_reserve_the_last_part():
    if connection.vendor != "postgresql":
        pytest.skip("Блокировки строк проверяются на PostgreSQL.")
    lot, warehouse, _ = _supply(quantity="1")
    actors = [make_technician(), make_technician()]
    demands = [_need(RepairOrderFactory(technician=user), lot, user, "1") for user in actors]
    begin = Barrier(2)

    def compete(pair):
        requirement, user = pair
        try:
            begin.wait(timeout=10)
            _reserve(requirement, lot, user, "1")
            return True
        except stock.InsufficientStock:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(compete, zip(demands, actors, strict=True)))
    assert sum(outcomes) == 1
    assert StockReservation.objects.get().reserved == 1
    assert selectors.lot_balance(lot, warehouse=warehouse) == 1
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 0
    assert StockMovement.objects.filter(lot=lot).count() == 1


@pytest.mark.django_db(transaction=True)
def test_sale_and_reservation_cannot_spend_the_same_free_stock():
    if connection.vendor != "postgresql":
        pytest.skip("Блокировки строк проверяются на PostgreSQL.")
    user = make_admin()
    lot, warehouse, _ = _supply(quantity="1")
    need = _need(RepairOrderFactory(), lot, user, "1")
    draft = sales.create_draft(user=user)
    sales.add_item(sale=draft, lot=lot, quantity="1")
    begin = Barrier(2)

    def compete(operation):
        try:
            begin.wait(timeout=10)
            operation()
            return True
        except stock.InsufficientStock:
            return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as executor:
        reserved, sold = executor.map(
            compete,
            (lambda: _reserve(need, lot, user, "1"), lambda: sales.post(sale=draft, user=user)),
        )
    assert int(reserved) + int(sold) == 1
    assert StockReservation.objects.count() == int(reserved)
    assert StockMovement.objects.filter(kind=MovementKind.SALE_OUT).count() == int(sold)
    assert selectors.lot_balance(lot, warehouse=warehouse) == int(reserved)
    assert selectors.lot_balance(lot, warehouse=warehouse, available_only=True) == 0


def test_repair_shortage_after_reservation_and_consumption():
    from django.utils import timezone

    from apps.orders.requirement_selectors import with_reservations
    from apps.trade.services import supply
    from tests.factories import SupplierFactory

    user = make_admin()
    lot, _, _ = _supply(quantity="2")
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    need = _need(order, lot, user, "3")
    reserved = _reserve(need, lot, user, "1")
    with_reservations([need])
    assert (need.outstanding, need.free_stock, need.shortage) == (2, 1, 1)
    issued = requirements.give_out(requirement=need, reservation=reserved, quantity="1", user=user)
    requirements.use(requirement=need, reservation=issued, quantity="1", user=user)
    requirements.reserve_and_use(requirement=need, lot=lot, quantity="1", price=None, user=user)
    with_reservations([need])
    assert (need.outstanding, need.free_stock, need.shortage) == (1, 0, 1)
    args = dict(
        supplier=SupplierFactory(),
        user=user,
        comment="",
        expected_on=timezone.localdate(),
        items=[dict(part=lot.part, requirement=need, quantity="1", expected_shortage=Decimal("1"))],
    )
    request = supply.create_request(**args)
    with pytest.raises(BusinessRuleViolation):
        supply.create_request(**args)
    supply.confirm_request(request)
    with_reservations([need])
    assert (need.outstanding, need.expected, need.shortage) == (1, 1, 0)
