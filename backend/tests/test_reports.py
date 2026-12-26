"""Тесты отчётов: контрольные примеры, BR-29, BR-39, склад без давальческих."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from django.utils import timezone
from openpyxl import load_workbook

from apps.finance.models import CashDirection, CashKind, PaymentKind, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.loaners.models import LoanerItemState, LoanerResolution
from apps.orders.models import OrderStatus
from apps.orders.services import works as works_service
from apps.reports import selectors as reports
from apps.reports.selectors.common import ReportPeriod, report_requires_view_cost
from apps.reports.services.export import export_report_xlsx
from apps.trade.models import SaleReturn
from apps.trade.services import sales as sales_service
from apps.trade.services.purchases import PurchaseItemInput, create_draft
from apps.trade.services.purchases import post as post_purchase
from apps.warehouse.models import LotCondition, LotSource, MovementKind, StockLot
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.consignment import receive_from_client
from tests.factories import (
    ClientFactory,
    DeviceFactory,
    LoanerIssueFactory,
    LoanerItemFactory,
    OrderPartFactory,
    OrderWorkFactory,
    PartFactory,
    RepairOrderFactory,
    SupplierFactory,
    UserFactory,
    WarehouseFactory,
    WorkTypeFactory,
    make_receptionist,
    make_technician,
    service_main_warehouse,
)


def _receive_lot(
    *,
    part=None,
    quantity: Decimal = Decimal("10"),
    unit_cost: str = "100.00",
    condition: str = LotCondition.NEW,
    user=None,
    received_at=None,
) -> StockLot:
    user = user or UserFactory()
    part = part or PartFactory(sale_price="200.00")
    lot = stock_service.create_lot(
        part=part,
        condition=condition,
        unit_cost=unit_cost,
        source=LotSource.PURCHASE,
        source_ref="purchase:report-test",
        sale_price="200.00",
        received_at=received_at or timezone.now(),
    )
    stock_service.receive(
        lot=lot,
        warehouse=service_main_warehouse(),
        quantity=quantity,
        kind=MovementKind.PURCHASE_IN,
        document_ref=f"purchase:report:{lot.pk}",
        user=user,
        owner=None,
    )
    return lot


@pytest.mark.django_db
def test_orders_by_status_control_example() -> None:
    tech = make_technician()
    wt = WorkTypeFactory(price="500.00")
    open_order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, technician=tech)
    ready = RepairOrderFactory(status=OrderStatus.READY, technician=tech)
    works_service.add_work(order=open_order, work_type=wt, user=tech, performer=tech)
    works_service.add_work(order=ready, work_type=wt, user=tech, performer=tech)

    rows = {r.status: r for r in reports.orders_by_status()}
    assert rows[OrderStatus.IN_REPAIR].orders_count == 1
    assert rows[OrderStatus.IN_REPAIR].works_total == Decimal("500.00")
    assert rows[OrderStatus.READY].orders_count == 1
    assert rows[OrderStatus.READY].amount_total == Decimal("500.00")


@pytest.mark.django_db
def test_overdue_orders_excludes_closed() -> None:
    now = timezone.now()
    overdue = RepairOrderFactory(
        status=OrderStatus.IN_REPAIR,
        promised_at=now - timedelta(days=3),
    )
    RepairOrderFactory(
        status=OrderStatus.ISSUED,
        promised_at=now - timedelta(days=10),
        closed_at=now,
    )
    RepairOrderFactory(status=OrderStatus.READY, promised_at=now + timedelta(days=1))

    rows = reports.overdue_orders(now=now)
    assert [r.order_id for r in rows] == [overdue.pk]
    assert rows[0].days_overdue >= 3


@pytest.mark.django_db
def test_avg_repair_time_by_device_kind() -> None:
    client = ClientFactory()
    laptop = DeviceFactory(client=client, kind="Ноутбук")
    phone = DeviceFactory(client=client, kind="Телефон")
    t0 = timezone.now() - timedelta(days=10)
    t1 = timezone.now() - timedelta(days=4)
    RepairOrderFactory(
        client=client,
        device=laptop,
        status=OrderStatus.ISSUED,
        accepted_at=t0,
        closed_at=t0 + timedelta(days=4),
    )
    RepairOrderFactory(
        client=client,
        device=laptop,
        status=OrderStatus.ISSUED,
        accepted_at=t0,
        closed_at=t0 + timedelta(days=6),
    )
    RepairOrderFactory(
        client=client,
        device=phone,
        status=OrderStatus.ISSUED,
        accepted_at=t1,
        closed_at=t1 + timedelta(days=2),
    )

    by_kind = {r.device_kind: r for r in reports.avg_repair_time()}
    assert by_kind["Ноутбук"].orders_count == 2
    assert by_kind["Ноутбук"].avg_days == Decimal("5.00")
    assert by_kind["Телефон"].avg_days == Decimal("2.00")


@pytest.mark.django_db
def test_technician_output_period_uses_closed_at() -> None:
    """Период technician-output — по closed_at, не accepted_at."""
    tech = make_technician(username="tech-period")
    wt = WorkTypeFactory(price="100.00")
    in_period = timezone.now().replace(year=2026, month=3, day=15, hour=12)
    out_period = timezone.now().replace(year=2026, month=1, day=10, hour=12)
    order_in = RepairOrderFactory(
        status=OrderStatus.IN_REPAIR,
        technician=tech,
        accepted_at=out_period,
    )
    order_out = RepairOrderFactory(
        status=OrderStatus.IN_REPAIR,
        technician=tech,
        accepted_at=in_period,
    )
    works_service.add_work(order=order_in, work_type=wt, user=tech, performer=tech, quantity="2")
    works_service.add_work(order=order_out, work_type=wt, user=tech, performer=tech, quantity="5")
    type(order_in).objects.filter(pk=order_in.pk).update(
        status=OrderStatus.ISSUED,
        closed_at=in_period,
    )
    type(order_out).objects.filter(pk=order_out.pk).update(
        status=OrderStatus.ISSUED,
        closed_at=out_period,
    )

    period = ReportPeriod(date_from=date(2026, 3, 1), date_to=date(2026, 3, 31))
    rows = {r.technician_id: r for r in reports.technician_output(period=period)}
    assert tech.pk in rows
    assert rows[tech.pk].works_total == Decimal("200.00")
    assert rows[tech.pk].orders_count == 1


@pytest.mark.django_db
def test_technician_output_share() -> None:
    a = make_technician(username="tech-a")
    b = make_technician(username="tech-b")
    wt = WorkTypeFactory(price="100.00")
    order_a = RepairOrderFactory(status=OrderStatus.IN_REPAIR, technician=a)
    order_b = RepairOrderFactory(status=OrderStatus.IN_REPAIR, technician=b)
    works_service.add_work(order=order_a, work_type=wt, user=a, performer=a, quantity="3")
    works_service.add_work(order=order_b, work_type=wt, user=b, performer=b, quantity="1")

    rows = {r.technician_id: r for r in reports.technician_output()}
    assert rows[a.pk].works_total == Decimal("300.00")
    assert rows[b.pk].works_total == Decimal("100.00")
    assert rows[a.pk].revenue_share == Decimal("0.75")
    assert rows[b.pk].revenue_share == Decimal("0.25")


@pytest.mark.django_db
def test_loaners_on_hand_deposits() -> None:
    item = LoanerItemFactory(state=LoanerItemState.AT_CLIENT)
    issue = LoanerIssueFactory(
        item=item,
        deposit_amount=Decimal("1500.00"),
        resolution=LoanerResolution.PENDING,
        due_date=timezone.localdate() - timedelta(days=1),
    )
    LoanerIssueFactory(
        deposit_amount=Decimal("500.00"),
        resolution=LoanerResolution.RETURNED,
        resolved_at=timezone.now(),
    )

    report = reports.loaners_on_hand()
    assert report.deposits_total == Decimal("1500.00")
    assert len(report.rows) == 1
    assert report.rows[0].issue_id == issue.pk
    assert report.rows[0].overdue is True


@pytest.mark.django_db
def test_br29_revenue_excludes_deposits() -> None:
    """Выручка кассы не включает залоги (BR-29)."""
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="1000.00"),
        user=user,
    )
    payments_service.pay_order(
        order=order,
        amount="1000.00",
        method=PaymentMethod.CASH,
        kind=PaymentKind.FINAL,
        user=user,
    )
    cash_service.register(
        direction=CashDirection.IN,
        kind=CashKind.DEPOSIT_IN,
        amount="3000.00",
        method=PaymentMethod.CASH,
        document_ref="loanerissue:1",
        user=user,
    )

    breakdown = reports.revenue()
    cash = reports.cash_report()

    assert breakdown.cash_revenue == Decimal("1000.00")
    assert cash.revenue == Decimal("1000.00")
    assert cash.deposits_in == Decimal("3000.00")
    assert cash.deposits_on_hand == Decimal("3000.00")
    # Залог не в выручке.
    assert cash.revenue + cash.deposits_in == Decimal("4000.00")

    sheet = load_workbook(BytesIO(export_report_xlsx(name="cash"))).active
    amounts = dict(sheet.iter_rows(min_row=2, values_only=True))
    assert amounts["revenue"] == "1000.00"
    assert amounts["deposits_in"] == "3000.00"
    assert amounts["balance"] == "4000.00"


@pytest.mark.django_db
def test_gross_margin_directions_sum_to_total() -> None:
    user = make_receptionist()
    tech = make_technician()
    lot_new = _receive_lot(unit_cost="40.00", quantity=Decimal("5"), user=user)
    lot_used = _receive_lot(
        unit_cost="20.00",
        quantity=Decimal("5"),
        condition=LotCondition.USED,
        user=user,
    )

    closed_at = timezone.now()
    order = RepairOrderFactory(
        status=OrderStatus.ISSUED,
        technician=tech,
        closed_at=closed_at,
        accepted_at=closed_at - timedelta(days=2),
    )
    OrderWorkFactory(
        order=order,
        work_type=WorkTypeFactory(price="500.00"),
        price=Decimal("500.00"),
        performer=tech,
    )
    OrderPartFactory(
        order=order,
        lot=lot_new,
        quantity=Decimal("1"),
        price=Decimal("100.00"),
        unit_cost=Decimal("40.00"),
        is_consignment=False,
    )
    OrderPartFactory(
        order=order,
        lot=lot_used,
        quantity=Decimal("1"),
        price=Decimal("60.00"),
        unit_cost=Decimal("20.00"),
        is_consignment=False,
    )

    sale_lot = _receive_lot(unit_cost="50.00", quantity=Decimal("2"), user=user)
    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=sale_lot, quantity="1", price="120.00")
    sales_service.post(sale=sale, user=user, method=PaymentMethod.CASH)

    item = LoanerItemFactory(
        exchange_price=Decimal("2000.00"),
        acquired_cost=Decimal("800.00"),
        invested_cost=Decimal("100.00"),
        state=LoanerItemState.SOLD,
    )
    LoanerIssueFactory(
        item=item,
        order=order,
        resolution=LoanerResolution.EXCHANGED,
        resolved_at=closed_at,
        deposit_amount=Decimal("0.00"),
    )

    report = reports.gross_margin()
    by_dir = {d.direction: d for d in report.directions}

    assert by_dir["works"].margin == Decimal("500.00")
    assert by_dir["parts_new"].margin == Decimal("60.00")  # 100 - 40
    assert by_dir["parts_used"].margin == Decimal("40.00")  # 60 - 20
    assert by_dir["exchange"].margin == Decimal("1100.00")  # 2000 - 900
    assert by_dir["sales"].margin == Decimal("70.00")  # 120 - 50

    assert report.total_margin == money_sum(d.margin for d in report.directions)
    assert report.total_margin == Decimal("1770.00")
    assert report.total_revenue == money_sum(d.revenue for d in report.directions)
    assert report.total_cost == money_sum(d.cost for d in report.directions)


def money_sum(values) -> Decimal:
    return sum(values, Decimal("0.00"))


@pytest.mark.django_db
def test_stock_value_excludes_consignment() -> None:
    """Стоимость склада сервиса не включает давальческие партии."""
    user = UserFactory()
    client = ClientFactory()
    part = PartFactory(min_stock=Decimal("1"))
    _receive_lot(part=part, quantity=Decimal("4"), unit_cost="50.00", user=user)

    client_wh = WarehouseFactory(client=client)
    receive_from_client(
        client=client,
        warehouse=client_wh,
        user=user,
        items=[
            {
                "part": part,
                "quantity": Decimal("10"),
                "client_unit_price": "999.00",
            }
        ],
    )

    report = reports.stock_balances()
    assert report.service_value_total == Decimal("200.00")  # 4 × 50
    assert report.consignment_quantity_total == Decimal("10.000")
    # Давальческие не раздувают стоимость сервиса.
    assert all(
        row.service_value == Decimal("0.00") or row.consignment_quantity >= Decimal("0")
        for row in report.rows
    )
    service_rows = [r for r in report.rows if r.quantity > 0]
    assert sum((r.service_value for r in service_rows), Decimal("0.00")) == Decimal("200.00")


@pytest.mark.django_db
def test_below_min_stock_and_stale_lots() -> None:
    user = UserFactory()
    low = PartFactory(min_stock=Decimal("5"), article="LOW-1")
    ok = PartFactory(min_stock=Decimal("1"), article="OK-1")
    _receive_lot(part=low, quantity=Decimal("2"), user=user)
    _receive_lot(part=ok, quantity=Decimal("10"), user=user)

    below = {r.article: r for r in reports.below_min_stock()}
    assert "LOW-1" in below
    assert below["LOW-1"].deficit == Decimal("3.000")
    assert "OK-1" not in below

    old = timezone.now() - timedelta(days=120)
    stale_lot = _receive_lot(quantity=Decimal("1"), unit_cost="10.00", user=user, received_at=old)
    # Движение прихода тоже старое — двигаем created_at.
    stale_lot.movements.update(created_at=old)

    stale = reports.stale_lots(days=90, now=timezone.now())
    assert any(r.lot_id == stale_lot.pk for r in stale)


@pytest.mark.django_db
def test_parts_consumption_repair_vs_sale() -> None:
    user = make_receptionist()
    part = PartFactory()
    repair_lot = _receive_lot(part=part, quantity=Decimal("5"), user=user)
    sale_lot = _receive_lot(part=part, quantity=Decimal("5"), user=user)

    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    OrderPartFactory(
        order=order,
        lot=repair_lot,
        quantity=Decimal("2"),
        price=Decimal("100.00"),
        unit_cost=Decimal("50.00"),
    )
    stock_service.issue(
        lot=repair_lot,
        warehouse=service_main_warehouse(),
        quantity=Decimal("2"),
        kind=MovementKind.ORDER_OUT,
        document_ref=f"repairorder:{order.pk}",
        user=user,
        owner=None,
    )

    sale = sales_service.create_draft(user=user)
    sales_service.add_item(sale=sale, lot=sale_lot, quantity="3", price="150.00")
    sales_service.post(sale=sale, user=user, method=PaymentMethod.CASH)

    rows = {r.part_id: r for r in reports.parts_consumption()}
    assert rows[part.pk].repair_qty == Decimal("2.000")
    assert rows[part.pk].sale_qty == Decimal("3.000")
    assert rows[part.pk].total_qty == Decimal("5.000")


@pytest.mark.django_db
def test_purchase_expenses_control() -> None:
    user = UserFactory()
    supplier = SupplierFactory(name="Поставщик А")
    purchase = create_draft(
        supplier=supplier,
        user=user,
        items=[
            PurchaseItemInput(
                part=PartFactory(),
                condition="new",
                quantity="2",
                unit_cost="75.00",
            )
        ],
    )
    post_purchase(purchase=purchase, user=user)

    report = reports.purchase_expenses()
    assert report.total == Decimal("150.00")
    assert report.by_supplier[0].supplier_name == "Поставщик А"
    assert report.by_supplier[0].amount == Decimal("150.00")


@pytest.mark.django_db
def test_client_repair_history() -> None:
    client = ClientFactory()
    device = DeviceFactory(client=client, kind="Принтер")
    other = ClientFactory()
    o1 = RepairOrderFactory(client=client, device=device)
    RepairOrderFactory(client=other)

    rows = reports.client_repair_history(client=client)
    assert [r.order_id for r in rows] == [o1.pk]
    assert "Принтер" in rows[0].device_label


@pytest.mark.django_db
def test_client_stock_and_consignment_wrap() -> None:
    user = UserFactory()
    client = ClientFactory()
    wh = WarehouseFactory(client=client)
    part = PartFactory()
    receive_from_client(
        client=client,
        warehouse=wh,
        user=user,
        items=[{"part": part, "quantity": Decimal("3"), "client_unit_price": "10.00"}],
    )

    stock = reports.client_stock(client=client)
    assert len(stock) == 1
    assert stock[0].quantity == Decimal("3.000")

    statement = reports.client_consignment_statement(client=client)
    assert statement.closing_balance == Decimal("3.000")
    assert statement.receipts == Decimal("3.000")


@pytest.mark.django_db
def test_dashboard_tiles_and_hrefs() -> None:
    RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    RepairOrderFactory(status=OrderStatus.READY)
    now = timezone.now()
    RepairOrderFactory(
        status=OrderStatus.DIAGNOSTICS,
        promised_at=now - timedelta(days=1),
    )
    LoanerIssueFactory(resolution=LoanerResolution.PENDING)
    part = PartFactory(min_stock=Decimal("10"))
    _receive_lot(part=part, quantity=Decimal("1"))

    snap = reports.dashboard(now=now)
    assert snap.orders_in_progress >= 3
    assert snap.orders_ready == 1
    assert snap.orders_overdue >= 1
    assert snap.loaners_on_hand >= 1
    assert snap.below_min_stock >= 1
    keys = {t.key for t in snap.tiles}
    assert keys == {
        "orders_in_progress",
        "orders_ready",
        "orders_overdue",
        "revenue_today",
        "loaners_on_hand",
        "below_min_stock",
    }
    assert all(t.href for t in snap.tiles)


@pytest.mark.django_db
def test_br39_report_requires_view_cost_matrix() -> None:
    """Имена отчётов с себестоимостью помечены для API (BR-39)."""
    assert report_requires_view_cost("gross-margin") is True
    assert report_requires_view_cost("stock-balances") is True
    assert report_requires_view_cost("stale-lots") is True
    assert report_requires_view_cost("purchase-expenses") is True
    assert report_requires_view_cost("revenue") is False
    assert report_requires_view_cost("cash") is False
    assert report_requires_view_cost("below-min-stock") is False


@pytest.mark.django_db
def test_xlsx_export_matches_json_rows() -> None:
    tech = make_technician()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR, technician=tech)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="250.00"),
        user=tech,
        performer=tech,
    )

    json_rows = reports.orders_by_status()
    payload = export_report_xlsx(name="orders-by-status")
    wb = load_workbook(BytesIO(payload))
    ws = wb.active
    headers = [c.value for c in ws[1]]
    assert headers == [
        "status",
        "orders_count",
        "works_total",
        "parts_total",
        "amount_total",
    ]
    excel_statuses = {ws.cell(row=i, column=1).value for i in range(2, ws.max_row + 1)}
    assert {r.status for r in json_rows} == excel_statuses


@pytest.mark.django_db
def test_revenue_document_breakdown() -> None:
    user = make_receptionist()
    closed_at = timezone.now()
    order = RepairOrderFactory(
        status=OrderStatus.ISSUED,
        discount="25.00",
        closed_at=closed_at,
        accepted_at=closed_at - timedelta(days=1),
    )
    OrderWorkFactory(
        order=order,
        work_type=WorkTypeFactory(price="400.00"),
        price=Decimal("400.00"),
    )
    lot = _receive_lot(unit_cost="30.00", user=user)
    OrderPartFactory(
        order=order,
        lot=lot,
        quantity=Decimal("1"),
        price=Decimal("80.00"),
        unit_cost=Decimal("30.00"),
    )

    period = ReportPeriod(
        date_from=timezone.localdate(closed_at),
        date_to=timezone.localdate(closed_at),
    )
    breakdown = reports.revenue(period=period)
    assert breakdown.works == Decimal("400.00")
    assert breakdown.parts == Decimal("80.00")
    assert breakdown.order_discounts == Decimal("25.00")
    assert breakdown.document_total == Decimal("455.00")
    margin = reports.gross_margin(period=period)
    assert margin.total_revenue == breakdown.document_total
    assert margin.total_margin == Decimal("425.00")

    revenue_file = export_report_xlsx(name="revenue", period=period)
    amounts = dict(
        load_workbook(BytesIO(revenue_file)).active.iter_rows(min_row=2, values_only=True)
    )
    assert amounts["order_discounts"] == "25.00"
    assert amounts["document_total"] == "455.00"
    margin_file = export_report_xlsx(name="gross-margin", period=period)
    rows = list(load_workbook(BytesIO(margin_file)).active.values)
    assert rows[-1] == ("total", "455.00", "30.00", "425.00")


@pytest.mark.django_db
def test_sale_returns_reduce_document_revenue_and_cost_in_return_period() -> None:
    user = make_receptionist()
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    lot = _receive_lot(unit_cost="40.00", user=user)
    sale = sales_service.create_draft(user=user, date_value=yesterday, discount="20.00")
    [item] = sales_service.add_item(sale=sale, lot=lot, quantity="2", price="100.00")
    sale = sales_service.post(sale=sale, user=user, method=PaymentMethod.CASH)
    sale_period = ReportPeriod(date_from=yesterday, date_to=yesterday)
    refund_period = ReportPeriod(date_from=today, date_to=today)

    sales_service.create_return(
        sale=sale, items=[{"sale_item": item.pk, "quantity": "1"}], user=user
    )

    assert reports.revenue(period=sale_period).document_total == Decimal("180.00")
    assert reports.revenue(period=refund_period).document_total == Decimal("-90.00")
    refund_margin = reports.gross_margin(period=refund_period)
    assert refund_margin.total_cost == Decimal("-40.00")
    assert refund_margin.total_margin == Decimal("-50.00")
    assert reports.gross_margin().total_margin == Decimal("50.00")

    sales_service.create_return(
        sale=sale, items=[{"sale_item": item.pk, "quantity": "1"}], user=user
    )
    assert reports.revenue().document_total == Decimal("0.00")
    margin = reports.gross_margin()
    assert margin.total_cost == Decimal("0.00")
    assert margin.total_margin == Decimal("0.00")


@pytest.mark.django_db
def test_reports_round_each_document_before_summing_period():
    user = UserFactory()
    supplier = SupplierFactory()
    for _ in range(2):
        purchase = create_draft(
            supplier=supplier,
            user=user,
            items=[
                PurchaseItemInput(
                    part=PartFactory(),
                    condition=LotCondition.NEW,
                    quantity="0.500",
                    unit_cost="0.01",
                    sale_price=None,
                )
            ],
        )
        post_purchase(purchase=purchase, user=user)
        order = RepairOrderFactory(status=OrderStatus.ISSUED, closed_at=timezone.now())
        OrderWorkFactory(order=order, price=Decimal("0.01"), quantity=Decimal("0.500"))
    assert reports.revenue().document_total == Decimal("0.02")
    assert reports.gross_margin().total_revenue == Decimal("0.02")
    expenses = reports.purchase_expenses()
    assert expenses.total == expenses.by_supplier[0].amount == Decimal("0.02")
    assert expenses.total == -cash_service.balance()


@pytest.mark.django_db
def test_parts_and_works_round_together_in_document_revenue():
    order = RepairOrderFactory(status=OrderStatus.ISSUED, closed_at=timezone.now())
    OrderWorkFactory(order=order, price=Decimal("1.01"), quantity=Decimal("0.500"))
    OrderPartFactory(order=order, price=Decimal("1.01"), quantity=Decimal("0.500"))
    from apps.orders.selectors import order_totals

    totals = order_totals(order=order)
    assert totals.works_total + totals.parts_total == totals.total == Decimal("1.01")
    assert reports.revenue().document_total == Decimal("1.01")
    assert reports.gross_margin().total_revenue == Decimal("1.01")


@pytest.mark.django_db
def test_sale_cost_rounds_per_sale_and_reconciles_across_partial_returns():
    user = UserFactory()
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    lot = _receive_lot(unit_cost="0.01", user=user)
    for _ in range(2):
        sale = sales_service.create_draft(user=user, date_value=yesterday)
        [item] = sales_service.add_item(sale=sale, lot=lot, quantity="0.5", price="10")
        sale = sales_service.post(sale=sale, user=user)
    assert reports.gross_margin().total_cost == Decimal("0.02")
    for day in (yesterday, today):
        receipt = sales_service.create_return(
            sale=sale, items=[{"sale_item": item.pk, "quantity": "0.25"}], user=user
        )
        SaleReturn.objects.filter(pk=receipt.pk).update(date=day)
    assert reports.gross_margin(period=ReportPeriod(date_to=yesterday)).total_cost == Decimal(
        "0.02"
    )
    assert reports.gross_margin(period=ReportPeriod(date_from=today)).total_cost == Decimal("-0.01")
    assert reports.gross_margin().total_cost == Decimal("0.01")


@pytest.mark.django_db
def test_daily_cash_advance_before_midnight_and_refund():
    from unittest.mock import patch

    from apps.orders.selectors import order_debt

    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.READY)
    works_service.add_work(order=order, work_type=WorkTypeFactory(price="1000.00"), user=user)
    midnight = timezone.localtime().replace(hour=0, minute=0, second=0, microsecond=0)
    today = midnight.date()
    period = ReportPeriod(today, today)
    with patch("django.utils.timezone.now", return_value=midnight - timedelta(microseconds=1)):
        payments_service.pay_order(
            order=order,
            amount="300.00",
            method=PaymentMethod.CASH,
            kind=PaymentKind.ADVANCE,
            user=user,
        )
    assert order_debt(order=order) == 700
    with patch("django.utils.timezone.now", return_value=midnight):
        payments_service.pay_order(
            order=order,
            amount="700.00",
            method=PaymentMethod.CASH,
            kind=PaymentKind.FINAL,
            user=user,
        )
    assert (
        reports.dashboard(now=midnight).revenue_today
        == reports.cash_report(period=period).revenue
        == 700
    )
    payments_service.refund_order(
        order=order, amount="50.00", method=PaymentMethod.CASH, user=user, reason="Возврат"
    )
    report = reports.revenue(period=period)
    assert report.cash_refunds == 50
    assert report.cash_revenue == reports.dashboard(now=midnight).revenue_today == 650
