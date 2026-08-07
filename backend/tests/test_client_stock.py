from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.orders import selectors as order_selectors
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import (
    ClientReceiptStatus,
    LotSource,
    MovementKind,
    StockMovement,
)
from apps.warehouse.services import consignment as consignment_service
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.consignment import (
    ConsignmentNotSellable,
    ForeignPartInOrder,
)
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    WarehouseFactory,
    consignment_zone_warehouse,
    make_receptionist,
    service_main_warehouse,
)


def _create_order(*, client=None, receptionist=None):
    user = receptionist or make_receptionist()
    cl = client or ClientFactory()
    device = DeviceFactory(client=cl)
    return orders_service.create(
        client=cl,
        device=device,
        defect_declared="Неисправность",
        receptionist=user,
    )


@pytest.mark.django_db
def test_receive_from_client_creates_zero_cost_owned_lots() -> None:
    user = make_receptionist()
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    part = PartFactory(sale_price="500.00")

    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=warehouse,
        document_number="НАКЛ-1",
        document_date=timezone.localdate(),
        user=user,
        items=[
            {
                "part": part,
                "quantity": Decimal("3"),
                "client_unit_price": "1500.00",
            }
        ],
    )

    assert receipt.status == ClientReceiptStatus.POSTED
    assert receipt.items.count() == 1
    item = receipt.items.get()
    lot = item.lot
    assert lot is not None
    assert lot.source == LotSource.CLIENT
    assert lot.unit_cost == Decimal("0.00")
    assert item.client_unit_price == Decimal("1500.00")
    assert stock_selectors.lot_balance(lot, warehouse=warehouse, owner=client) == Decimal("3")
    assert StockMovement.objects.filter(lot=lot, kind=MovementKind.CLIENT_IN).count() == 1


@pytest.mark.django_db
def test_br08_take_for_repair_changes_warehouse_keeps_owner() -> None:
    user = make_receptionist()
    client = ClientFactory()
    client_wh = WarehouseFactory(client=client)
    zone = consignment_zone_warehouse()
    part = PartFactory()
    order = _create_order(client=client, receptionist=user)

    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[{"part": part, "quantity": Decimal("2"), "client_unit_price": "0"}],
    )
    lot = receipt.items.get().lot

    movements = consignment_service.take_for_repair(
        lot=lot,
        quantity=Decimal("1"),
        order=order,
        user=user,
    )

    assert len(movements) == 2
    assert {m.kind for m in movements} == {
        MovementKind.TRANSFER_OUT,
        MovementKind.TRANSFER_IN,
    }
    assert stock_selectors.lot_balance(lot, warehouse=client_wh, owner=client) == Decimal("1")
    assert stock_selectors.lot_balance(lot, warehouse=zone, owner=client) == Decimal("1")
    # BR-08: владелец не зависит от склада.
    assert all(m.owner_id == client.pk for m in movements)


@pytest.mark.django_db
def test_br09_consignment_lot_not_sellable() -> None:
    user = make_receptionist()
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=warehouse,
        user=user,
        items=[{"part": PartFactory(), "quantity": Decimal("1"), "client_unit_price": "0"}],
    )
    lot = receipt.items.get().lot

    assert consignment_service.lot_is_sellable(lot=lot) is False
    assert stock_selectors.lot_is_sellable(lot=lot) is False

    with pytest.raises(ConsignmentNotSellable) as exc:
        consignment_service.assert_lot_sellable(lot=lot)

    assert exc.value.code == "consignment_not_sellable"
    assert exc.value.rule == "BR-09"
    # TODO(слой 09): вызов assert_lot_sellable из trade/services/sales.py


@pytest.mark.django_db
def test_br10_foreign_consignment_part_rejected() -> None:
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
    lot = receipt.items.get().lot
    order = _create_order(client=owner, receptionist=user)
    consignment_service.take_for_repair(lot=lot, quantity=Decimal("1"), order=order, user=user)

    foreign_order = _create_order(client=other, receptionist=user)

    with pytest.raises(ForeignPartInOrder) as exc:
        parts_service.add_part(
            order=foreign_order,
            lot=lot,
            quantity=Decimal("1"),
            user=user,
        )

    assert exc.value.code == "foreign_part_in_order"
    assert exc.value.rule == "BR-10"
    zone = consignment_zone_warehouse()
    assert stock_selectors.lot_balance(lot, warehouse=zone, owner=owner) == Decimal("1")
    assert foreign_order.parts.count() == 0


@pytest.mark.django_db
def test_br11_consignment_part_zero_price_no_totals_impact() -> None:
    user = make_receptionist()
    client = ClientFactory()
    warehouse = WarehouseFactory(client=client)
    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=warehouse,
        user=user,
        items=[
            {
                "part": PartFactory(sale_price="999.00"),
                "quantity": Decimal("1"),
                "client_unit_price": "400.00",
            }
        ],
    )
    lot = receipt.items.get().lot
    order = _create_order(client=client, receptionist=user)
    consignment_service.take_for_repair(lot=lot, quantity=Decimal("1"), order=order, user=user)

    (line,) = parts_service.add_part(
        order=order,
        lot=lot,
        quantity=Decimal("1"),
        price="999.00",  # попытка задать цену игнорируется (BR-11)
        user=user,
    )

    assert line.is_consignment is True
    assert line.price == Decimal("0.00")
    assert line.unit_cost == Decimal("0.00")
    totals = order_selectors.order_totals(order=order)
    assert totals.parts_total == Decimal("0.00")
    assert totals.cost_total == Decimal("0.00")
    assert totals.margin == totals.total
    assert totals.total == Decimal("0.00")


@pytest.mark.django_db
def test_br12_consignment_excluded_from_stock_value() -> None:
    user = make_receptionist()
    main = service_main_warehouse()
    client = ClientFactory()
    client_wh = WarehouseFactory(client=client)

    own = stock_service.create_lot(
        part=PartFactory(),
        condition="new",
        unit_cost="50.00",
        source=LotSource.PURCHASE,
        source_ref="purchase:br12",
    )
    stock_service.receive(
        lot=own,
        warehouse=main,
        quantity=Decimal("2"),
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:br12",
        user=user,
    )

    consignment_service.receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[
            {
                "part": PartFactory(),
                "quantity": Decimal("10"),
                "client_unit_price": "1000.00",
            }
        ],
    )

    # Только сервисные: 2 × 50 = 100 (BR-12).
    assert stock_selectors.stock_value(warehouse=main) == Decimal("100.00")
    assert stock_selectors.stock_value() == Decimal("100.00")


@pytest.mark.django_db
def test_return_to_client_moves_from_zone_to_client_warehouse() -> None:
    user = make_receptionist()
    client = ClientFactory()
    client_wh = WarehouseFactory(client=client)
    zone = consignment_zone_warehouse()
    order = _create_order(client=client, receptionist=user)

    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[{"part": PartFactory(), "quantity": Decimal("5"), "client_unit_price": "0"}],
    )
    lot = receipt.items.get().lot
    consignment_service.take_for_repair(lot=lot, quantity=Decimal("5"), order=order, user=user)

    consignment_service.return_to_client(
        lot=lot,
        quantity=Decimal("2"),
        warehouse=client_wh,
        user=user,
    )

    assert stock_selectors.lot_balance(lot, warehouse=zone, owner=client) == Decimal("3")
    assert stock_selectors.lot_balance(lot, warehouse=client_wh, owner=client) == Decimal("2")


@pytest.mark.django_db
def test_receive_removed_part_on_client_warehouse() -> None:
    user = make_receptionist()
    client = ClientFactory()
    client_wh = WarehouseFactory(client=client)
    order = _create_order(client=client, receptionist=user)
    part = PartFactory()

    lot = consignment_service.receive_removed_part(
        order=order,
        part=part,
        quantity=Decimal("1"),
        warehouse=client_wh,
        user=user,
    )

    assert lot.source == LotSource.CLIENT
    assert lot.unit_cost == Decimal("0.00")
    assert lot.condition == "used"
    assert stock_selectors.lot_balance(lot, warehouse=client_wh, owner=client) == Decimal("1")


@pytest.mark.django_db
def test_client_movements_period_matches_sum() -> None:
    user = make_receptionist()
    client = ClientFactory()
    client_wh = WarehouseFactory(client=client)
    part = PartFactory()

    consignment_service.receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[{"part": part, "quantity": Decimal("4"), "client_unit_price": "10.00"}],
    )
    order = _create_order(client=client, receptionist=user)
    lot = stock_selectors.client_stock(client=client, warehouse=client_wh)[0].lot
    consignment_service.take_for_repair(lot=lot, quantity=Decimal("1"), order=order, user=user)

    now = timezone.now()
    movements = list(
        stock_selectors.client_movements(
            client=client,
            period=(now - timedelta(days=1), now + timedelta(days=1)),
        )
    )
    assert movements
    assert sum((m.quantity for m in movements), Decimal("0")) == Decimal("4")


@pytest.mark.django_db
def test_take_for_repair_rejects_service_lot() -> None:
    user = make_receptionist()
    client = ClientFactory()
    order = _create_order(client=client, receptionist=user)
    main = service_main_warehouse()
    lot = stock_service.create_lot(
        part=PartFactory(),
        condition="new",
        unit_cost="10.00",
        source=LotSource.PURCHASE,
        source_ref="purchase:x",
    )
    stock_service.receive(
        lot=lot,
        warehouse=main,
        quantity=Decimal("1"),
        kind=MovementKind.PURCHASE_IN,
        document_ref="purchase:x",
        user=user,
    )

    with pytest.raises(BusinessRuleViolation) as exc:
        consignment_service.take_for_repair(
            lot=lot,
            quantity=Decimal("1"),
            order=order,
            user=user,
        )

    assert exc.value.code == "not_consignment_lot"
