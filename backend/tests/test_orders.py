from __future__ import annotations

import re
import threading
import time
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import OperationalError, connection, transaction
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.orders import selectors
from apps.orders.models import (
    ClosureType,
    OrderNumberCounter,
    OrderStatus,
    RepairOrder,
    StatusChange,
)
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.orders.services import work_types
from apps.orders.services import works as works_service
from apps.orders.services.orders import InvalidTransition, OrderClosed
from apps.trade.services import sales as sales_service
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotSource, MovementKind, StockLot, StockMovement
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.stock import InsufficientStock
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    WorkTypeFactory,
    make_receptionist,
    make_technician,
    service_main_warehouse,
)
from tests.factories.orders import RepairOrderFactory, record_passed_quality


def _receive_lot(
    *,
    quantity: Decimal = Decimal("10"),
    unit_cost: Decimal | str = "50.00",
    sale_price: Decimal | str | None = "200.00",
    part=None,
    user=None,
) -> StockLot:
    usr = user or make_receptionist()
    main = service_main_warehouse()
    lot = stock_service.create_lot(
        part=part or PartFactory(sale_price="150.00"),
        condition="new",
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:test",
        sale_price=sale_price,
    )
    stock_service.receive(
        lot=lot,
        warehouse=main,
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:test",
        user=usr,
    )
    return lot


def _create_order(**kwargs) -> RepairOrder:
    receptionist = kwargs.pop("receptionist", None) or make_receptionist()
    client = kwargs.pop("client", None) or ClientFactory()
    device = kwargs.pop("device", None) or DeviceFactory(client=client)
    return orders_service.create(
        client=client,
        device=device,
        defect_declared=kwargs.pop("defect_declared", "Не включается"),
        receptionist=receptionist,
        **kwargs,
    )


@pytest.mark.django_db
def test_sales_and_orders_share_yearly_number_sequence() -> None:
    user = make_receptionist()
    first = _create_order(receptionist=user)
    sale = sales_service.create_draft(user=user)
    second = _create_order(receptionist=user)
    year, n = first.number.split("-")
    assert sale.number == f"{year}-{int(n) + 1:05d}"
    assert second.number == f"{year}-{int(n) + 2:05d}"


@pytest.mark.django_db
def test_create_allows_empty_defect() -> None:
    order = _create_order(defect_declared="   ")
    assert order.defect_declared == ""


@pytest.mark.django_db
def test_create_many_atomic() -> None:
    client = ClientFactory()
    devices = [DeviceFactory(client=client) for _ in range(3)]
    receptionist = make_receptionist()
    created = orders_service.create_many(
        client=client,
        items=[{"device": device, "defect_declared": ""} for device in devices],
        receptionist=receptionist,
    )
    assert len(created) == 3
    assert len({row.number for row in created}) == 3


@pytest.mark.django_db
def test_create_many_rejects_duplicate_device() -> None:
    client = ClientFactory()
    device = DeviceFactory(client=client)
    receptionist = make_receptionist()
    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.create_many(
            client=client,
            items=[{"device": device}, {"device": device}],
            receptionist=receptionist,
        )
    assert exc.value.code == "duplicate_device"


@pytest.mark.django_db
def test_br13_order_number_format_and_unique() -> None:
    year = timezone.localdate().year
    first = _create_order()
    second = _create_order()

    pattern = re.compile(rf"^{year}-\d{{5}}$")
    assert pattern.match(first.number)
    assert pattern.match(second.number)
    assert first.number != second.number
    assert first.barcode.startswith("1")
    assert OrderNumberCounter.objects.get(year=year).last_value >= 2


@pytest.mark.django_db(transaction=True)
def test_br13_concurrent_create_yields_unique_numbers() -> None:
    """Параллельный приём не даёт одинаковых номеров (счётчик с select_for_update)."""
    client = ClientFactory()
    device_a = DeviceFactory(client=client)
    device_b = DeviceFactory(client=client)
    receptionist = make_receptionist()
    barrier = threading.Barrier(2)
    results: list[str] = []
    errors: list[str] = []

    def _enable_busy_timeout() -> None:
        if connection.vendor != "sqlite":
            return
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA busy_timeout=5000")

    def try_create(device) -> None:
        try:
            _enable_busy_timeout()
            barrier.wait(timeout=5)
            for _attempt in range(30):
                try:
                    with transaction.atomic():
                        order = orders_service.create(
                            client=client,
                            device=device,
                            defect_declared="Гонка номеров",
                            receptionist=receptionist,
                        )
                    results.append(order.number)
                    return
                except OperationalError:
                    time.sleep(0.05)
            errors.append("OperationalError")
        except Exception as exc:  # noqa: BLE001 — фиксируем исход гонки
            errors.append(f"{type(exc).__name__}:{exc}")
        finally:
            connection.close()

    threads = [
        threading.Thread(target=try_create, args=(device_a,)),
        threading.Thread(target=try_create, args=(device_b,)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=20)

    assert not errors, errors
    assert len(results) == 2
    assert results[0] != results[1]
    assert RepairOrder.objects.filter(number__in=results).count() == 2


# BR-14. Сверяем маршрут независимо от TRANSITIONS, чтобы изменение правил
# не меняло автоматически и ожидаемый результат тестов.
EXPECTED_TRANSITIONS = {
    OrderStatus.ACCEPTED: [OrderStatus.IN_REPAIR, OrderStatus.DIAGNOSTICS, OrderStatus.DECLINED],
    OrderStatus.DIAGNOSTICS: [OrderStatus.IN_REPAIR, OrderStatus.APPROVAL, OrderStatus.IRREPARABLE],
    OrderStatus.APPROVAL: [OrderStatus.AWAITING_PARTS, OrderStatus.IN_REPAIR, OrderStatus.DECLINED],
    OrderStatus.AWAITING_PARTS: [OrderStatus.IN_REPAIR],
    OrderStatus.IN_REPAIR: [OrderStatus.QUALITY_CHECK, OrderStatus.IRREPARABLE],
    OrderStatus.QUALITY_CHECK: [OrderStatus.READY, OrderStatus.IN_REPAIR, OrderStatus.IRREPARABLE],
    OrderStatus.READY: [OrderStatus.ISSUED, OrderStatus.QUALITY_CHECK],
    OrderStatus.DECLINED: [OrderStatus.ISSUED],
    OrderStatus.IRREPARABLE: [OrderStatus.ISSUED],
    OrderStatus.ISSUED: [],
}


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("from_status", "to_status"),
    [
        (src, dst)
        for src, targets in EXPECTED_TRANSITIONS.items()
        for dst in targets
        if (src, dst)
        not in {
            (OrderStatus.QUALITY_CHECK, OrderStatus.IN_REPAIR),
            (OrderStatus.QUALITY_CHECK, OrderStatus.READY),
        }
    ],
)
def test_br14_allowed_transition_succeeds(from_status: str, to_status: str) -> None:
    user = make_receptionist()
    order = RepairOrderFactory(status=from_status, closed_at=None)

    updated = orders_service.transition(order=order, to_status=to_status, user=user, comment="ок")

    assert updated.status == to_status
    if to_status == OrderStatus.ISSUED:
        assert updated.closed_at is not None
        assert updated.closure_type in {
            ClosureType.REPAIR,
            ClosureType.DECLINED,
            ClosureType.IRREPARABLE,
            "",
        }


@pytest.mark.django_db
@pytest.mark.parametrize("from_status", OrderStatus.values)
def test_br14_forbidden_transition_raises_invalid_transition(from_status: str) -> None:
    user = make_receptionist()
    issued = from_status == OrderStatus.ISSUED
    order = RepairOrderFactory(
        status=from_status,
        closed_at=timezone.now() if issued else None,
        closure_type=ClosureType.REPAIR if issued else "",
    )
    for target in OrderStatus.values:
        if target in EXPECTED_TRANSITIONS[from_status]:
            continue
        with pytest.raises(InvalidTransition) as exc:
            orders_service.transition(order=order, to_status=target, user=user)
        assert exc.value.code == "invalid_transition"
        assert exc.value.rule == "BR-14"

    order.refresh_from_db()
    assert order.status == from_status
    assert not StatusChange.objects.filter(order=order).exists()


@pytest.mark.django_db
def test_br14_available_transitions_match_workflow() -> None:
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.APPROVAL)
    assert (
        orders_service.available_transitions(order, user)
        == EXPECTED_TRANSITIONS[OrderStatus.APPROVAL]
    )


@pytest.mark.django_db
def test_br15_transition_appends_status_change_with_author() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    assert StatusChange.objects.filter(order=order).count() == 1
    initial = StatusChange.objects.get(order=order, to_status=OrderStatus.ACCEPTED)
    assert initial.user_id == user.pk
    assert initial.from_status == ""
    assert initial.created_at is not None

    orders_service.transition(
        order=order,
        to_status=OrderStatus.DIAGNOSTICS,
        user=user,
        comment="На диагностику",
    )

    changes = list(selectors.status_history(order=order))
    assert len(changes) == 2
    last = changes[-1]
    assert last.from_status == OrderStatus.ACCEPTED
    assert last.to_status == OrderStatus.DIAGNOSTICS
    assert last.user_id == user.pk
    assert last.comment == "На диагностику"
    # История неизменяема: у записи нет updated_at, сервисы только append.
    field_names = {f.name for f in StatusChange._meta.get_fields()}
    assert "updated_at" not in field_names
    initial.refresh_from_db()
    assert initial.to_status == OrderStatus.ACCEPTED
    assert initial.comment == "Приём оборудования"


@pytest.mark.django_db
def test_br15_status_change_not_rewritten_by_later_transition() -> None:
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.ACCEPTED)
    first = StatusChange.objects.create(
        order=order,
        from_status="",
        to_status=OrderStatus.ACCEPTED,
        user=user,
        comment="было",
    )
    orders_service.transition(
        order=order,
        to_status=OrderStatus.DIAGNOSTICS,
        user=user,
        comment="новое",
    )
    first.refresh_from_db()
    assert first.comment == "было"
    assert first.to_status == OrderStatus.ACCEPTED


@pytest.mark.django_db
def test_add_part_issues_stock_and_snapshots_unit_cost() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="77.50", sale_price="300.00", user=user)
    main = service_main_warehouse()

    created = parts_service.add_part(
        order=order,
        lot=lot,
        quantity=Decimal("2"),
        user=user,
    )

    assert len(created) == 1
    line = created[0]
    assert line.unit_cost == Decimal("77.50")
    assert line.price == Decimal("300.00")
    assert line.quantity == Decimal("2")
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("3")
    movement = StockMovement.objects.get(document_ref=f"orderpart:{line.pk}")
    assert movement.kind == MovementKind.ORDER_OUT
    assert movement.quantity == Decimal("-2")


@pytest.mark.django_db
def test_add_part_fifo_when_lot_omitted() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    part = PartFactory(sale_price="100.00")
    older = _receive_lot(
        part=part,
        quantity=Decimal("2"),
        unit_cost="40.00",
        sale_price="100.00",
        user=user,
    )
    newer = _receive_lot(
        part=part,
        quantity=Decimal("5"),
        unit_cost="60.00",
        sale_price="100.00",
        user=user,
    )
    # Явно разводим FIFO по received_at.
    older.received_at = timezone.now() - timedelta(days=2)
    older.save(update_fields=["received_at", "updated_at"])
    newer.received_at = timezone.now()
    newer.save(update_fields=["received_at", "updated_at"])

    created = parts_service.add_part(
        order=order,
        part=part,
        quantity=Decimal("3"),
        user=user,
    )

    assert len(created) == 2
    assert created[0].lot_id == older.pk
    assert created[0].quantity == Decimal("2")
    assert created[0].unit_cost == Decimal("40.00")
    assert created[1].lot_id == newer.pk
    assert created[1].quantity == Decimal("1")
    assert created[1].unit_cost == Decimal("60.00")


@pytest.mark.django_db
def test_remove_part_returns_stock_via_order_return() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    lot = _receive_lot(quantity=Decimal("4"), user=user)
    main = service_main_warehouse()
    (line,) = parts_service.add_part(order=order, lot=lot, quantity=Decimal("1"), user=user)
    line_id = line.pk

    parts_service.remove_part(order_part=line, user=user)

    assert not order.parts.filter(pk=line_id).exists()
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("4")
    assert StockMovement.objects.filter(
        document_ref=f"orderpart:{line_id}",
        kind=MovementKind.ORDER_RETURN,
    ).exists()


@pytest.mark.django_db
def test_add_part_insufficient_stock_does_not_create_line() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    lot = _receive_lot(quantity=Decimal("1"), user=user)

    with pytest.raises(InsufficientStock) as exc:
        parts_service.add_part(order=order, lot=lot, quantity=Decimal("2"), user=user)

    assert exc.value.code == "insufficient_stock"
    assert order.parts.count() == 0
    assert stock_selectors.lot_balance(lot, warehouse=service_main_warehouse(), owner=None) == (
        Decimal("1")
    )


@pytest.mark.django_db
def test_br18_order_totals_with_discount() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user, discount="50.00")
    work_type = WorkTypeFactory(price="500.00")
    works_service.add_work(
        order=order,
        work_type=work_type,
        user=user,
        quantity="2",
        discount="20.00",
    )
    lot = _receive_lot(quantity=Decimal("5"), unit_cost="30.00", sale_price="100.00", user=user)
    parts_service.add_part(order=order, lot=lot, quantity=Decimal("1"), price="100.00", user=user)

    totals = selectors.order_totals(order=order)

    # Работы: 2*500 - 20 = 980; запчасти: 100; скидка заказа: 50 → 1030.
    assert totals.works_total == Decimal("980.00")
    assert totals.parts_total == Decimal("100.00")
    assert totals.loaner_total == Decimal("0.00")
    assert totals.discount == Decimal("50.00")
    assert totals.total == Decimal("1030.00")
    assert totals.cost_total == Decimal("30.00")
    assert totals.margin == Decimal("1000.00")


@pytest.mark.django_db
def test_br18_default_work_price_from_work_type() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    work_type = WorkTypeFactory(price="750.00")

    line = works_service.add_work(order=order, work_type=work_type, user=user)

    assert line.price == Decimal("750.00")
    assert selectors.works_total(order=order) == Decimal("750.00")


@pytest.mark.django_db
def test_br20_closed_order_rejects_works_and_parts() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    for to_status in (
        OrderStatus.DIAGNOSTICS,
        OrderStatus.APPROVAL,
        OrderStatus.IN_REPAIR,
        OrderStatus.QUALITY_CHECK,
    ):
        orders_service.transition(order=order, to_status=to_status, user=user)
    record_passed_quality(order)
    orders_service.transition(order=order, to_status=OrderStatus.READY, user=user)
    orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)
    order.refresh_from_db()

    assert order.closed_at is not None
    assert order.closure_type == ClosureType.REPAIR

    work_type = WorkTypeFactory()
    with pytest.raises(OrderClosed) as exc_work:
        works_service.add_work(order=order, work_type=work_type, user=user)
    assert exc_work.value.code == "order_closed"
    assert exc_work.value.rule == "BR-20"

    lot = _receive_lot(user=user)
    with pytest.raises(OrderClosed) as exc_part:
        parts_service.add_part(order=order, lot=lot, quantity=Decimal("1"), user=user)
    assert exc_part.value.code == "order_closed"

    with pytest.raises(OrderClosed):
        orders_service.assign_technician(
            order=order,
            user=user,
            technician=make_technician(),
        )

    order.refresh_from_db()
    assert order.works.count() == 0
    assert order.parts.count() == 0


@pytest.mark.django_db
def test_br20_open_warranty_return_creates_new_order() -> None:
    user = make_receptionist()
    closed_at = timezone.now() - timedelta(days=5)
    source = RepairOrderFactory(
        status=OrderStatus.ISSUED,
        closed_at=closed_at,
        closure_type=ClosureType.REPAIR,
        warranty_days=30,
        receptionist=user,
    )
    source_status = source.status
    source_closed = source.closed_at

    child = orders_service.open_warranty_return(
        order=source,
        user=user,
        defect_declared="Снова не включается",
        comment="По гарантии",
    )

    source.refresh_from_db()
    assert source.status == source_status == OrderStatus.ISSUED
    assert source.closed_at == source_closed
    assert child.pk != source.pk
    assert child.warranty_of_id == source.pk
    assert child.status == OrderStatus.ACCEPTED
    assert child.closed_at is None
    assert child.closure_type == ""
    assert child.issued_with_debt is False
    assert child.client_id == source.client_id
    assert child.device_id == source.device_id
    assert child.number != source.number
    assert child.barcode
    assert child.barcode != source.barcode
    change = StatusChange.objects.get(order=child, to_status=OrderStatus.ACCEPTED)
    assert change.from_status == ""
    assert change.comment == "По гарантии"

    work_type = WorkTypeFactory(price="100.00")
    line = works_service.add_work(order=child, work_type=work_type, user=user)
    assert line.pk is not None
    assert source.works.count() == 0


@pytest.mark.django_db
def test_br20_open_warranty_return_rejects_expired() -> None:
    user = make_receptionist()
    source = RepairOrderFactory(
        status=OrderStatus.ISSUED,
        closed_at=timezone.now() - timedelta(days=40),
        closure_type=ClosureType.REPAIR,
        warranty_days=30,
    )
    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.open_warranty_return(
            order=source,
            user=user,
            defect_declared="Снова сломалось",
        )
    assert exc.value.code == "warranty_expired"
    assert exc.value.rule == "BR-20"
    assert RepairOrder.objects.filter(warranty_of=source).count() == 0


@pytest.mark.django_db
def test_br20_open_warranty_return_rejects_not_issued() -> None:
    user = make_receptionist()
    source = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.open_warranty_return(
            order=source,
            user=user,
            defect_declared="Ещё на ремонте",
        )
    assert exc.value.code == "order_not_issued"
    assert RepairOrder.objects.filter(warranty_of=source).count() == 0


@pytest.mark.django_db
def test_create_uses_company_default_warranty_days() -> None:
    from apps.common.models import CompanySettings

    settings_row = CompanySettings.get_solo()
    settings_row.default_warranty_days = 45
    settings_row.save(update_fields=["default_warranty_days", "updated_at"])

    order = _create_order()
    assert order.warranty_days == 45


@pytest.mark.django_db
def test_br40_technician_sees_only_assigned_orders() -> None:
    tech_a = make_technician()
    tech_b = make_technician()
    receptionist = make_receptionist()
    mine = RepairOrderFactory(technician=tech_a, receptionist=receptionist)
    RepairOrderFactory(technician=tech_b, receptionist=receptionist)
    RepairOrderFactory(technician=None, receptionist=receptionist)

    visible = list(selectors.orders_visible_to(user=tech_a))
    assert [o.pk for o in visible] == [mine.pk]
    assert selectors.get_order_for_user(order_id=mine.pk, user=tech_a) == mine
    other = RepairOrderFactory(technician=tech_b, receptionist=receptionist)
    assert selectors.get_order_for_user(order_id=other.pk, user=tech_a) is None


@pytest.mark.django_db
def test_br40_receptionist_sees_all_orders() -> None:
    receptionist = make_receptionist()
    tech = make_technician()
    a = RepairOrderFactory(technician=tech, receptionist=receptionist)
    b = RepairOrderFactory(technician=None, receptionist=receptionist)

    ids = set(selectors.orders_visible_to(user=receptionist).values_list("pk", flat=True))
    assert {a.pk, b.pk} <= ids


@pytest.mark.django_db
def test_create_rejects_device_from_other_client() -> None:
    receptionist = make_receptionist()
    client = ClientFactory()
    other_device = DeviceFactory()

    with pytest.raises(BusinessRuleViolation) as exc:
        orders_service.create(
            client=client,
            device=other_device,
            defect_declared="Трещина",
            receptionist=receptionist,
        )

    assert exc.value.code == "device_client_mismatch"
    assert RepairOrder.objects.count() == 0


@pytest.mark.django_db
def test_remove_work_blocked_when_closed() -> None:
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    work_type = WorkTypeFactory(price="100.00")
    line = works_service.add_work(order=order, work_type=work_type, user=user)
    from apps.finance.models import PaymentKind, PaymentMethod
    from apps.finance.services import payments as payments_service

    payments_service.pay_order(
        order=order,
        amount="100.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.FINAL,
        user=user,
    )
    orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=user)

    with pytest.raises(OrderClosed) as exc:
        works_service.remove_work(order_work=line, user=user)

    assert exc.value.code == "order_closed"
    assert order.works.filter(pk=line.pk).exists()


@pytest.mark.django_db
def test_add_works_bulk_success() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    wt1 = WorkTypeFactory(price="100.00")
    wt2 = WorkTypeFactory(price="200.00")

    created = works_service.add_works(
        order=order,
        user=user,
        items=[
            {"work_type": wt1, "quantity": "1"},
            {"work_type": wt2, "quantity": "2", "discount": "50.00"},
        ],
    )

    assert len(created) == 2
    assert order.works.count() == 2
    assert selectors.works_total(order=order) == Decimal("450.00")


@pytest.mark.django_db
def test_add_works_inactive_type_rolls_back() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    active = WorkTypeFactory(price="100.00", is_active=True)
    inactive = WorkTypeFactory(price="50.00", is_active=False)

    with pytest.raises(BusinessRuleViolation) as exc:
        works_service.add_works(
            order=order,
            user=user,
            items=[
                {"work_type": active, "quantity": "1"},
                {"work_type": inactive, "quantity": "1"},
            ],
        )

    assert exc.value.code == "work_type_inactive"
    assert order.works.count() == 0


@pytest.mark.django_db
def test_add_parts_bulk_insufficient_rolls_back_all() -> None:
    user = make_receptionist()
    order = _create_order(receptionist=user)
    lot_ok = _receive_lot(quantity=Decimal("5"), user=user)
    lot_short = _receive_lot(quantity=Decimal("1"), user=user)

    with pytest.raises(InsufficientStock):
        parts_service.add_parts(
            order=order,
            user=user,
            items=[
                {"lot": lot_ok, "quantity": Decimal("2")},
                {"lot": lot_short, "quantity": Decimal("2")},
            ],
        )

    assert order.parts.count() == 0
    assert stock_selectors.lot_balance(lot_ok, warehouse=service_main_warehouse(), owner=None) == (
        Decimal("5")
    )
    assert stock_selectors.lot_balance(
        lot_short,
        warehouse=service_main_warehouse(),
        owner=None,
    ) == Decimal("1")


@pytest.mark.django_db
def test_add_parts_bulk_foreign_consignment_rolls_back() -> None:
    from apps.warehouse.services import consignment as consignment_service
    from apps.warehouse.services.consignment import ForeignPartInOrder
    from tests.factories import WarehouseFactory, consignment_zone_warehouse

    user = make_receptionist()
    owner = ClientFactory()
    other = ClientFactory()
    warehouse = WarehouseFactory(client=owner)
    receipt = consignment_service.receive_from_client(
        client=owner,
        warehouse=warehouse,
        user=user,
        items=[{"part": PartFactory(), "quantity": Decimal("1"), "client_unit_price": "0"}],
    )
    consignment_lot = receipt.items.get().lot
    owner_order = _create_order(client=owner, receptionist=user)
    consignment_service.take_for_repair(
        lot=consignment_lot,
        quantity=Decimal("1"),
        order=owner_order,
        user=user,
    )
    foreign_order = _create_order(client=other, receptionist=user)
    own_lot = _receive_lot(quantity=Decimal("3"), user=user)

    with pytest.raises(ForeignPartInOrder) as exc:
        parts_service.add_parts(
            order=foreign_order,
            user=user,
            items=[
                {"lot": own_lot, "quantity": Decimal("1")},
                {"lot": consignment_lot, "quantity": Decimal("1")},
            ],
        )

    assert exc.value.rule == "BR-10"
    assert foreign_order.parts.count() == 0
    assert stock_selectors.lot_balance(own_lot, warehouse=service_main_warehouse(), owner=None) == (
        Decimal("3")
    )
    assert stock_selectors.lot_balance(
        consignment_lot,
        warehouse=consignment_zone_warehouse(),
        owner=owner,
    ) == Decimal("1")


@pytest.mark.django_db
def test_bulk_transition_partial_success_loaner_block() -> None:
    from apps.loaners.services import issues as issues_service
    from tests.factories.loaners import LoanerItemFactory

    user = make_receptionist()
    ok_order = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    blocked = RepairOrderFactory(status=OrderStatus.READY, closed_at=None)
    item = LoanerItemFactory()
    issues_service.issue(
        order=blocked,
        item=item,
        deposit_amount="0.00",
        due_date=(timezone.now() + timedelta(days=3)).date(),
        user=user,
    )

    result = orders_service.bulk_transition(
        order_ids=[ok_order.pk, blocked.pk],
        to_status=OrderStatus.ISSUED,
        user=user,
    )

    assert result["succeeded"] == [ok_order.pk]
    assert len(result["failed"]) == 1
    assert result["failed"][0]["id"] == blocked.pk
    assert result["failed"][0]["code"] == "loaner_issue_pending"
    assert result["failed"][0]["rule"] == "BR-16"
    ok_order.refresh_from_db()
    blocked.refresh_from_db()
    assert ok_order.status == OrderStatus.ISSUED
    assert blocked.status == OrderStatus.READY


@pytest.mark.django_db
def test_removing_paid_part_rolls_back_order_stock_and_payment():
    from apps.finance.services.payments import pay_order, refund_order

    user = make_receptionist()
    order = _create_order(receptionist=user)
    lot = _receive_lot(quantity=Decimal("4"), user=user)
    main = service_main_warehouse()
    (line,) = parts_service.add_part(order=order, lot=lot, quantity="1", price="100", user=user)
    pay_order(order=order, user=user, amount="100", method="cash", kind="advance")
    with pytest.raises(BusinessRuleViolation) as err:
        parts_service.remove_part(order_part=line, user=user)
    assert err.value.code == "order_overpay"
    assert order.parts.filter(pk=line.pk).exists()
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("3")
    assert order.payments.count() == 1 and selectors.order_debt(order=order) == 0
    refund_order(order=order, user=user, amount="100", method="cash")
    parts_service.remove_part(order_part=line, user=user)
    assert stock_selectors.lot_balance(lot, warehouse=main, owner=None) == Decimal("4")


@pytest.mark.django_db
def test_br18_work_price_is_preserved_when_catalog_changes() -> None:
    user = make_receptionist()
    order = RepairOrderFactory()
    work_type = work_types.create_work_type(name="Диагностика", price="120.05")
    first = works_service.add_work(order=order, user=user, work_type=work_type)
    work_types.update_work_type(
        work_type=work_type,
        name=" Диагностика платы ",
        price="200.50",
        category=" Электроника ",
        default_duration=30,
    )
    work_type.refresh_from_db()
    assert work_type.name == "Диагностика платы"
    assert work_type.category == "Электроника"
    assert work_type.default_duration == 30
    second = works_service.add_work(order=order, user=user, work_type=work_type)
    first.refresh_from_db()
    assert first.price == Decimal("120.05")
    assert second.price == Decimal("200.50")
    assert selectors.order_totals(order=order).total == Decimal("320.55")


@pytest.mark.django_db
def test_br41_deactivated_work_type_keeps_history_and_blocks_new_lines() -> None:
    user = make_receptionist()
    order = RepairOrderFactory()
    work_type = WorkTypeFactory(price="125.00")
    works_service.add_work(order=order, user=user, work_type=work_type)
    work_types.deactivate_work_type(work_type=work_type)
    work_type.refresh_from_db()
    with pytest.raises(BusinessRuleViolation) as exc:
        works_service.add_work(order=order, user=user, work_type=work_type)
    assert exc.value.code == "work_type_inactive"
    assert order.works.get().price == Decimal("125.00")
    work_types.update_work_type(work_type=work_type, is_active=True)
    work_type.refresh_from_db()
    assert work_type.is_active
    assert work_type.price == Decimal("125.00")


@pytest.mark.django_db
def test_negative_work_price_does_not_save_other_changes() -> None:
    work_type = WorkTypeFactory(name="Диагностика", price="120.00")
    with pytest.raises(BusinessRuleViolation) as exc:
        work_types.update_work_type(work_type=work_type, name="Замена", price="-0.01")
    assert exc.value.code == "negative_price"
    work_type.refresh_from_db()
    assert work_type.name == "Диагностика"
    assert work_type.price == Decimal("120.00")
