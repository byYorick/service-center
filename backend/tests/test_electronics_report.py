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
