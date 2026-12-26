from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from time import monotonic, sleep

import pytest
from django.db import connection, transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.common.services.request_replay import OperationResult, perform_once
from apps.finance.models import CashTransaction, Payment, PaymentKind, PaymentMethod
from apps.finance.services.payments import pay_order
from apps.orders.models import OrderStatus
from apps.orders.services import orders, parts, works
from apps.orders.services.orders import OrderClosed
from apps.warehouse import selectors
from apps.warehouse.models import LotCondition, LotSource, MovementKind
from apps.warehouse.services import inventory, stock
from tests.factories import (
    PartFactory,
    RepairOrderFactory,
    UserFactory,
    WorkTypeFactory,
    service_main_warehouse,
)


def _run_with_own_connection(operation: Callable[[], object], pids: Queue[int]) -> object:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            pids.put(cursor.fetchone()[0])
        return operation()
    finally:
        connection.close()


def _wait_for_lock(pid: int) -> None:
    deadline = monotonic() + 8
    while monotonic() < deadline:
        with connection.cursor() as cursor:
            cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pid])
            if cursor.fetchone()[0]:
                return
        sleep(0.02)
    pytest.fail("Параллельная операция не дождалась блокировки PostgreSQL")


@pytest.fixture
def postgres(db) -> None:
    if connection.vendor != "postgresql":
        pytest.skip("Требуются блокировки строк PostgreSQL")


@pytest.mark.django_db(transaction=True)
def test_br20_order_close_serializes_with_work_creation(postgres: None) -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.READY)
    work_type = WorkTypeFactory()
    pids: Queue[int] = Queue()

    def add_work():
        return works.add_work(order=order, work_type=work_type, user=user)

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        orders.transition(order=order, to_status=OrderStatus.ISSUED, user=user)
        future = pool.submit(_run_with_own_connection, add_work, pids)
        _wait_for_lock(pids.get(timeout=8))
    with pytest.raises(OrderClosed):
        future.result(timeout=8)
    assert not order.works.exists()


@pytest.mark.django_db(transaction=True)
def test_br20_order_close_serializes_with_part_issue(postgres: None) -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.READY)
    warehouse = service_main_warehouse()
    lot = stock.create_lot(
        part=PartFactory(), condition=LotCondition.NEW, unit_cost="40.00", source=LotSource.PURCHASE
    )
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="1",
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:test",
        user=user,
    )
    pids: Queue[int] = Queue()

    def add_part():
        return parts.add_part(order=order, lot=lot, quantity="1", user=user)

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        orders.transition(order=order, to_status=OrderStatus.ISSUED, user=user)
        future = pool.submit(_run_with_own_connection, add_part, pids)
        _wait_for_lock(pids.get(timeout=8))

    with pytest.raises(OrderClosed):
        future.result(timeout=8)
    assert not order.parts.exists()
    assert selectors.lot_balance(lot, warehouse=warehouse, owner=None) == 1


@pytest.mark.django_db(transaction=True)
def test_br17_order_close_waits_for_final_payment(postgres: None) -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.READY)
    works.add_work(order=order, work_type=WorkTypeFactory(price="100.00"), user=user)
    pids: Queue[int] = Queue()

    def close():
        return orders.transition(order=order, to_status=OrderStatus.ISSUED, user=user)

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        pay_order(
            order=order,
            amount="100.00",
            method=PaymentMethod.CASH,
            kind=PaymentKind.FINAL,
            user=user,
        )
        future = pool.submit(_run_with_own_connection, close, pids)
        _wait_for_lock(pids.get(timeout=8))

    assert future.result(timeout=8).status == OrderStatus.ISSUED
    assert Payment.objects.filter(order=order).count() == 1


@pytest.mark.django_db(transaction=True)
def test_br30_concurrent_payment_replay_creates_one_cash_entry(postgres: None) -> None:
    user = UserFactory()
    order = RepairOrderFactory(status=OrderStatus.READY)
    works.add_work(order=order, work_type=WorkTypeFactory(price="100.00"), user=user)
    pids: Queue[int] = Queue()

    def charge() -> OperationResult:
        payment = pay_order(
            order=order,
            amount="50.00",
            method=PaymentMethod.CASH,
            kind=PaymentKind.ADVANCE,
            user=user,
        )
        return OperationResult(201, {"id": payment.pk})

    def attempt():
        return perform_once(
            user_id=user.pk,
            key_digest="payment-key",
            request_digest="request",
            access_digest="access",
            execute=charge,
            check_access=lambda: None,
        )

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        result = attempt()
        future = pool.submit(_run_with_own_connection, attempt, pids)
        _wait_for_lock(pids.get(timeout=8))

    assert future.result(timeout=8) == result
    assert Payment.objects.filter(order=order).count() == 1
    assert CashTransaction.objects.filter(document_ref=f"order:{order.pk}").count() == 1


@pytest.mark.django_db(transaction=True)
def test_br02_inventory_reads_balance_after_locking_lot(postgres: None) -> None:
    user = UserFactory()
    warehouse = service_main_warehouse()
    lot = stock.create_lot(
        part=PartFactory(), condition=LotCondition.NEW, unit_cost="1.00", source=LotSource.PURCHASE
    )
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="5",
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:test",
        user=user,
    )
    draft = inventory.create_draft(warehouse=warehouse, user=user)
    inventory.set_item(inventory=draft, lot=lot, actual_quantity="4")
    pids: Queue[int] = Queue()

    def apply():
        return inventory.apply(inventory=draft, user=user)

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        stock.issue(
            lot=lot,
            warehouse=warehouse,
            quantity="2",
            kind=MovementKind.WRITE_OFF,
            document_ref="write_off:test",
            user=user,
        )
        future = pool.submit(_run_with_own_connection, apply, pids)
        _wait_for_lock(pids.get(timeout=8))
    with pytest.raises(BusinessRuleViolation) as conflict:
        future.result(timeout=8)
    assert conflict.value.code == "inventory_stock_changed"
    assert draft.items.get().expected_quantity == 5
    assert selectors.lot_balance(lot, warehouse=warehouse, owner=None) == 3


@pytest.mark.django_db
def test_br02_removing_same_order_part_twice_restores_stock_once() -> None:
    user = UserFactory()
    warehouse = service_main_warehouse()
    lot = stock.create_lot(
        part=PartFactory(), condition=LotCondition.NEW, unit_cost="1.00", source=LotSource.PURCHASE
    )
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="1",
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:test",
        user=user,
    )
    (order_part,) = parts.add_part(order=RepairOrderFactory(), lot=lot, quantity="1", user=user)
    stale = type(order_part).objects.get(pk=order_part.pk)
    parts.remove_part(order_part=order_part, user=user)
    parts.remove_part(order_part=stale, user=user)

    assert selectors.lot_balance(lot, warehouse=warehouse, owner=None) == 1


@pytest.mark.django_db(transaction=True)
def test_two_orders_compete_for_last_part(postgres: None) -> None:
    user = UserFactory()
    warehouse = service_main_warehouse()
    lot = stock.create_lot(
        part=PartFactory(), condition=LotCondition.NEW, unit_cost="1.00", source=LotSource.PURCHASE
    )
    stock.receive(
        lot=lot,
        warehouse=warehouse,
        quantity="1",
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:last",
        user=user,
    )
    first, second = RepairOrderFactory(), RepairOrderFactory()
    pids: Queue[int] = Queue()

    def competing_issue():
        return parts.add_part(order=second, lot=lot, quantity="1", user=user)

    with ThreadPoolExecutor(max_workers=1) as pool, transaction.atomic():
        parts.add_part(order=first, lot=lot, quantity="1", user=user)
        future = pool.submit(_run_with_own_connection, competing_issue, pids)
        _wait_for_lock(pids.get(timeout=8))

    with pytest.raises(stock.InsufficientStock):
        future.result(timeout=8)
    assert first.parts.count() == 1
    assert not second.parts.exists()
    assert selectors.lot_balance(lot, warehouse=warehouse, owner=None) == 0
