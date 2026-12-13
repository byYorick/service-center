from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.finance.models import CashDirection, CashKind
from apps.finance.services import cash
from apps.orders.models import ClosureType, OrderStatus
from apps.warehouse.models import MovementKind
from apps.warehouse.services import stock
from tests.factories import (
    RepairOrderFactory,
    StockLotFactory,
    WorkTypeFactory,
    make_admin,
    make_technician,
    service_main_warehouse,
)

pytestmark = pytest.mark.django_db


def test_electronics_report_reconciles_cash_stock_and_warranty(api_client):
    user = make_admin()
    lot = StockLotFactory(unit_cost="8.00")
    main = service_main_warehouse()
    stock.receive(
        lot=lot,
        warehouse=main,
        quantity="3",
        kind=MovementKind.OPENING_IN,
        document_ref="opening:report",
        user=user,
    )
    prior = RepairOrderFactory()
    now = timezone.now()
    RepairOrderFactory(
        client=prior.client,
        device=prior.device,
        status=OrderStatus.ISSUED,
        closure_type=ClosureType.REPAIR,
        closed_at=now,
        warranty_of=prior,
        accepted_at=now - timedelta(hours=2),
    )
    cash.register(
        direction=CashDirection.IN,
        kind=CashKind.REPAIR_REVENUE,
        amount="12.50",
        method="cash",
        document_ref="order:report",
        user=user,
    )
    api_client.force_authenticate(make_technician())
    endpoint = "/api/v1/reports/electronics/"
    assert api_client.get(endpoint).status_code == 403
    api_client.force_authenticate(user)
    report = api_client.get(endpoint)
    assert report.status_code == 200
    assert report.data["cash_revenue"] == "12.50"
    assert report.data["cash_period_net"] == "12.50"
    assert report.data["repairs"]["issued"] == 1
    assert report.data["repairs"]["warranty"] == 1
    assert report.data["repairs"]["average_seconds"] == 7200
    assert report.data["stock"][0]["article"] == lot.part.article
    assert report.data["stock"][0]["available"] == "3.000"
    assert Decimal(report.data["average_stock_cost"]) == Decimal("12.00")
    assert (
        api_client.get(endpoint, {"date_from": "2023-01-01", "date_to": "2026-01-01"}).status_code
        == 400
    )


def test_electronics_export_shows_repeated_intervals_and_all_stock_rows(api_client, monkeypatch):
    from io import BytesIO

    from openpyxl import load_workbook

    from apps.orders.models import StatusChange
    from tests.factories import PartFactory

    admin = make_admin()
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    order = RepairOrderFactory(accepted_at=now - timedelta(hours=5), status=OrderStatus.IN_REPAIR)
    stages = ("in_repair", "quality_check", "in_repair", "quality_check", "in_repair")
    for offset, state in enumerate(stages):
        row = StatusChange.objects.create(order=order, to_status=state, user=admin)
        StatusChange.objects.filter(pk=row.pk).update(created_at=now - timedelta(hours=5 - offset))
    PartFactory.create_batch(101, min_stock=Decimal("1"))
    service_main_warehouse()
    api_client.force_authenticate(admin)
    path = "/api/v1/reports/electronics/"
    start = timezone.localdate(now - timedelta(days=1)).isoformat()
    query = {"date_from": start, "page": 2}
    result = api_client.get(path, query)
    assert result.status_code == 200
    assert result.data["stock_rows"] == 101 and len(result.data["stock"]) == 1
    repair = next(
        item for item in result.data["activity"]["stages"] if item["status"] == "in_repair"
    )
    assert repair["interval_count"] == 3
    assert 10800 <= repair["seconds"] < 10900
    export = api_client.get(path, {**query, "format": "xlsx"})
    assert export.status_code == 200
    workbook = load_workbook(BytesIO(export.content))
    assert workbook["Основной склад"].max_row == 102
    rows = list(workbook["Этапы"].values)
    assert ("in_repair", 3, repair["seconds"]) in rows


def test_recorded_work_time_is_separate_from_price_and_unknown_time(api_client):
    user = make_admin()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    work = WorkTypeFactory(price="200.00")
    api_client.force_authenticate(user)
    url = f"/api/v1/orders/{order.pk}/works/"
    for data, minutes in (({"duration_minutes": 45}, 45), ({}, None)):
        result = api_client.post(url, {"work_type": work.pk, **data}, format="json")
        assert result.status_code == 201, result.data
        assert result.data["duration_minutes"] == minutes
        assert result.data["line_total"] == "200.00"
    assert api_client.post(url, {"work_type": work.pk, "duration_minutes": -1}).status_code == 400
    order.status = OrderStatus.ISSUED
    order.closure_type = ClosureType.REPAIR
    order.closed_at = timezone.now()
    order.save(update_fields=("status", "closure_type", "closed_at"))
    report = api_client.get("/api/v1/reports/electronics/")
    activity = report.data["activity"]
    assert activity["labor_minutes"] == 45
    assert activity["work_lines_with_duration"] == activity["work_lines_without_duration"] == 1


def test_repair_outcomes_use_the_reason_entered_at_issue(api_client):
    api_client.force_authenticate(make_admin())
    for state, outcome in (
        (OrderStatus.DECLINED, ClosureType.DECLINED),
        (OrderStatus.IRREPARABLE, ClosureType.IRREPARABLE),
    ):
        RepairOrderFactory(status=state)  # Такой же результат диагностики, но заказ ещё не выдан.
        order = RepairOrderFactory(status=state)
        issued = api_client.post(
            f"/api/v1/orders/{order.pk}/transition/", {"to_status": OrderStatus.ISSUED}
        )
        assert issued.status_code == 200, issued.data
        order.refresh_from_db()
        assert order.closure_type == outcome
    result = api_client.get("/api/v1/reports/electronics/")
    assert result.status_code == 200
    assert result.data["activity"]["declined"] == result.data["activity"]["irreparable"] == 1
    assert result.data["repairs"]["issued"] == 0
