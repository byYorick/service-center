"""Шесть сквозных сценариев из docs/08-testing.md (слой 15).

Сценарии 3–4 живут в test_loaners.py; здесь — 1, 2, 5, 6.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from apps.documents.models import DocumentType
from apps.documents.services.render import render_document
from apps.finance.models import PaymentKind, PaymentMethod
from apps.finance.services import payments as payments_service
from apps.orders import selectors as order_selectors
from apps.orders.models import ClosureType, OrderStatus
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.orders.services import works as works_service
from apps.reports import selectors as reports
from apps.trade import selectors as trade_selectors
from apps.trade.services import sales as sales_service
from apps.trade.services import teardown as teardown_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.trade.services.purchases import create_draft as create_purchase
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import LotCondition, LotSource, MovementKind, StorageLocationKind
from apps.warehouse.services import consignment as consignment_service
from apps.warehouse.services import inventory as inventory_service
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.storage_locations import system_location
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    PartFactory,
    SupplierFactory,
    UserFactory,
    WarehouseFactory,
    WorkTypeFactory,
    consignment_zone_warehouse,
    make_receptionist,
    make_technician,
    service_main_warehouse,
)
from tests.factories.orders import record_passed_quality


@pytest.mark.django_db
@pytest.mark.scenario
def test_scenario_ordinary_repair() -> None:
    """1. Обычный ремонт: приём → мастер → списание → работа → аванс → выдача → акт."""
    receptionist = make_receptionist()
    technician = make_technician()
    main = service_main_warehouse()
    client = ClientFactory()
    device = DeviceFactory(client=client)

    order = orders_service.create(
        client=client,
        device=device,
        defect_declared="Не включается",
        receptionist=receptionist,
    )
    acceptance_pdf = render_document(
        document_type=DocumentType.ACCEPTANCE_RECEIPT,
        object_id=order.pk,
    )
    assert acceptance_pdf[:4] == b"%PDF"

    orders_service.assign_technician(order=order, user=receptionist, technician=technician)

    part = PartFactory(sale_price="200.00")
    lot = stock_service.create_lot(
        part=part,
        condition=LotCondition.NEW,
        unit_cost="50.00",
        source=LotSource.PURCHASE,
        sale_price="200.00",
    )
    stock_service.receive(
        lot=lot,
        warehouse=main,
        quantity="2",
        kind=MovementKind.PURCHASE_IN,
        document_ref="scenario:repair",
        user=receptionist,
    )
    parts_service.add_part(order=order, lot=lot, quantity="1", price="200.00", user=receptionist)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="1000.00"),
        user=receptionist,
    )

    for to_status in (
        OrderStatus.DIAGNOSTICS,
        OrderStatus.APPROVAL,
        OrderStatus.IN_REPAIR,
        OrderStatus.QUALITY_CHECK,
    ):
        order = orders_service.transition(order=order, to_status=to_status, user=receptionist)

    record_passed_quality(order)
    order = orders_service.transition(order=order, to_status=OrderStatus.READY, user=receptionist)
    payments_service.pay_order(
        order=order,
        amount="500.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.ADVANCE,
        user=receptionist,
    )
    debt = order_selectors.order_money(order=order).debt
    payments_service.pay_order(
        order=order,
        amount=str(debt),
        method=PaymentMethod.CASH,
        kind=PaymentKind.FINAL,
        user=receptionist,
    )
    issued = orders_service.transition(order=order, to_status=OrderStatus.ISSUED, user=receptionist)
    assert issued.status == OrderStatus.ISSUED
    assert issued.closure_type == ClosureType.REPAIR

    pdf = render_document(document_type=DocumentType.WORK_ACT, object_id=order.pk)
    assert pdf[:4] == b"%PDF"

    # После оплат: кассовая выручка и валовая прибыль согласованы с суммой заказа.
    money = order_selectors.order_money(order=order)
    revenue = reports.revenue()
    margin = reports.gross_margin()
    assert money.paid == Decimal("1200.00")
    assert revenue.cash_revenue == Decimal("1200.00")
    assert revenue.document_total == Decimal("1200.00")
    assert margin.total_revenue == Decimal("1200.00")
    assert margin.total_margin == Decimal("1150.00")  # 1200 − себестоимость партии 50
    assert margin.total_margin == margin.total_revenue - margin.total_cost


@pytest.mark.django_db
@pytest.mark.scenario
def test_scenario_trade_turnover() -> None:
    """2. Товарный оборот: закупка new+used → продажа с выбором партии → маржа → возврат."""
    user = UserFactory()
    service_main_warehouse()
    part = PartFactory(sale_price="200.00")
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=part,
                condition=LotCondition.NEW,
                quantity="2",
                unit_cost="80.00",
                sale_price="200.00",
            ),
            PurchaseItemInput(
                part=part,
                condition=LotCondition.USED,
                quantity="2",
                unit_cost="30.00",
                sale_price="120.00",
            ),
        ],
    )
    posted_purchase = post_purchase(purchase=purchase, user=user)
    new_lot = posted_purchase.items.get(condition=LotCondition.NEW).lot
    used_lot = posted_purchase.items.get(condition=LotCondition.USED).lot

    sale = sales_service.create_draft(user=user)
    (item_new,) = sales_service.add_item(sale=sale, lot=new_lot, quantity="1", price="200.00")
    sales_service.add_item(sale=sale, lot=used_lot, quantity="1", price="120.00")
    posted_sale = sales_service.post(sale=sale, user=user)

    totals = trade_selectors.sale_totals(sale=posted_sale)
    assert totals.total == Decimal("320.00")
    assert totals.cost_total == Decimal("110.00")
    assert totals.margin == Decimal("210.00")

    sales_service.create_return(
        sale=posted_sale,
        items=[{"sale_item": item_new, "quantity": "1"}],
        user=user,
        method=PaymentMethod.CASH,
    )
    assert stock_selectors.lot_balance(
        new_lot, warehouse=service_main_warehouse(), owner=None
    ) == Decimal("2")


@pytest.mark.django_db
@pytest.mark.scenario
def test_scenario_teardown() -> None:
    """5. Разборка: покупка донора → распределение → продажа снятой детали."""
    user = UserFactory()
    service_main_warehouse()
    donor_part = PartFactory()
    harvest = PartFactory(sale_price="200.00")
    purchase = create_purchase(
        supplier=SupplierFactory(),
        user=user,
        items=[
            PurchaseItemInput(
                part=donor_part,
                condition=LotCondition.USED,
                quantity="1",
                unit_cost="100.00",
            )
        ],
    )
    donor = post_purchase(purchase=purchase, user=user).items.get().lot

    teardown = teardown_service.create_draft(user=user, source_lot=donor)
    item = teardown_service.add_item(
        teardown=teardown,
        part=harvest,
        quantity="1",
        estimated_value="100.00",
    )
    teardown_service.post(teardown=teardown, user=user)
    item.refresh_from_db()
    assert item.lot is not None
    assert item.allocated_cost == Decimal("100.00")

    quarantine = system_location(service_main_warehouse(), StorageLocationKind.QUARANTINE)
    stock_service.release_quarantine(
        lot=item.lot,
        location=quarantine,
        target=system_location(service_main_warehouse()),
        quantity="1",
        owner=None,
        user=user,
        document_ref="quarantine_release:scenario",
        comment="Проверен допуск",
    )

    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=item.lot, quantity="1", price="200.00")
    posted_sale = sales_service.post(sale=sale, user=user)
    totals = trade_selectors.sale_totals(sale=posted_sale)
    assert totals.margin == Decimal("100.00")


@pytest.mark.django_db
@pytest.mark.scenario
def test_scenario_consignment() -> None:
    """6. Давальческий: приход → забор → списание по нулю → работа → возврат → сверка."""
    user = make_receptionist()
    client = ClientFactory()
    client_wh = WarehouseFactory(client=client)
    consignment_zone_warehouse()
    part = PartFactory()
    order = orders_service.create(
        client=client,
        device=DeviceFactory(client=client),
        defect_declared="Нужна давальческая деталь",
        receptionist=user,
    )

    receipt = consignment_service.receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[{"part": part, "quantity": "3", "client_unit_price": "0"}],
    )
    lot = receipt.items.get().lot

    consignment_service.take_for_repair(lot=lot, quantity="2", order=order, user=user)
    parts_service.add_part(order=order, lot=lot, quantity="1", user=user)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="1500.00"),
        user=user,
    )

    totals = order_selectors.order_totals(order=order)
    assert totals.parts_total == Decimal("0.00")
    assert totals.works_total == Decimal("1500.00")

    consignment_service.return_to_client(
        lot=lot,
        quantity="1",
        warehouse=client_wh,
        user=user,
    )

    report = stock_selectors.client_consignment_report(client=client)
    assert report.receipts == Decimal("3")
    assert report.issued_to_orders == Decimal("1")
    assert report.closing_balance == report.opening_balance + report.movements_sum

    inv = inventory_service.create_draft(warehouse=client_wh, user=user)
    items = inventory_service.seed_client_reconciliation(inventory=inv)
    assert items
    assert all(i.expected_quantity == i.actual_quantity for i in items)
