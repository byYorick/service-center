"""API-тесты отчётов (слой 14, уровень API): JSON, xlsx, BR-39, BR-29."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal
from io import BytesIO

import pytest
from django.contrib.auth.models import Group, Permission
from django.utils import timezone
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.authentication import SessionRefreshToken as RefreshToken
from apps.finance.models import CashDirection, CashKind, PaymentKind, PaymentMethod
from apps.finance.services import cash as cash_service
from apps.finance.services import payments as payments_service
from apps.orders.models import OrderStatus
from apps.orders.services import works as works_service
from apps.reports.selectors.common import REPORTS_REQUIRING_VIEW_COST
from tests.factories import (
    ClientFactory,
    LoanerIssueFactory,
    RepairOrderFactory,
    WorkTypeFactory,
    make_admin,
    make_receptionist,
    make_storekeeper,
)


@pytest.fixture
def api() -> APIClient:
    return APIClient()


def _auth(user) -> dict[str, str]:
    access = str(RefreshToken.for_user(user).access_token)
    return {"HTTP_AUTHORIZATION": f"Bearer {access}"}


def _ensure_view_cost_perm() -> None:
    """Гарантирует наличие_cost в БД и назначение admin/storekeeper (миграции + pytest)."""
    from django.apps import apps as django_apps
    from django.contrib.auth.management import create_permissions

    for app_config in django_apps.get_app_configs():
        app_config.models_module = True
        create_permissions(app_config, verbosity=0)
        app_config.models_module = None

    perm = Permission.objects.filter(
        content_type__app_label="warehouse",
        content_type__model="stocklot",
        codename="view_cost",
    ).first()
    if perm is None:
        return
    for role in ("admin", "storekeeper"):
        group, _ = Group.objects.get_or_create(name=role)
        group.permissions.add(perm)


@pytest.fixture
def report_perms(db):
    _ensure_view_cost_perm()


@pytest.mark.django_db
def test_dashboard_requires_auth(api: APIClient) -> None:
    response = api.get("/api/v1/reports/dashboard/")
    assert response.status_code == 401


@pytest.mark.django_db
def test_dashboard_json(api: APIClient, report_perms) -> None:
    RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    RepairOrderFactory(status=OrderStatus.READY)
    user = make_receptionist()

    response = api.get("/api/v1/reports/dashboard/", **_auth(user))
    assert response.status_code == 200
    body = response.data
    assert "tiles" in body
    assert len(body["tiles"]) == 6
    assert all(tile["href"] for tile in body["tiles"])
    assert body["orders_in_progress"] >= 1
    assert body["orders_ready"] == 1
    assert isinstance(body["revenue_today"], str)


@pytest.mark.django_db
def test_orders_by_status_json(api: APIClient, report_perms) -> None:
    tech_user = make_receptionist(username="rec-orders-report")
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="250.00"),
        user=tech_user,
    )

    response = api.get("/api/v1/reports/orders-by-status/", **_auth(tech_user))
    assert response.status_code == 200
    results = response.data["results"]
    assert isinstance(results, list)
    row = next(r for r in results if r["status"] == OrderStatus.IN_REPAIR)
    assert row["orders_count"] >= 1
    assert row["works_total"] == "250.00"
    assert isinstance(row["amount_total"], str)


@pytest.mark.django_db
def test_unknown_report_400(api: APIClient, report_perms) -> None:
    user = make_receptionist()
    response = api.get("/api/v1/reports/not-a-real-report/", **_auth(user))
    assert response.status_code == 400
    assert response.data["code"] == "unknown_report"


@pytest.mark.django_db
def test_client_report_requires_client(api: APIClient, report_perms) -> None:
    user = make_receptionist()
    response = api.get("/api/v1/reports/client-stock/", **_auth(user))
    assert response.status_code == 400
    assert response.data["code"] == "client_required"


@pytest.mark.django_db
def test_client_stock_json(api: APIClient, report_perms) -> None:
    user = make_receptionist()
    client = ClientFactory()
    response = api.get(
        f"/api/v1/reports/client-stock/?client={client.pk}",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["results"] == []


@pytest.mark.django_db
def test_br29_revenue_excludes_deposits_via_api(api: APIClient, report_perms) -> None:
    """Косвенно BR-29: cash_revenue / cash.revenue без залогов."""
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
        document_ref="loanerissue:api-br29",
        user=user,
    )

    revenue = api.get("/api/v1/reports/revenue/", **_auth(user))
    assert revenue.status_code == 200
    assert revenue.data["cash_revenue"] == "1000.00"

    cash = api.get("/api/v1/reports/cash/", **_auth(user))
    assert cash.status_code == 200
    assert cash.data["revenue"] == "1000.00"
    assert cash.data["deposits_in"] == "3000.00"


@pytest.mark.django_db
def test_br39_receptionist_forbidden_on_cost_reports(api: APIClient, report_perms) -> None:
    receptionist = make_receptionist()
    for name in sorted(REPORTS_REQUIRING_VIEW_COST):
        response = api.get(f"/api/v1/reports/{name}/", **_auth(receptionist))
        assert response.status_code == 403, name
        assert response.data["code"] == "permission_denied"
        assert response.data["rule"] == "BR-39"


@pytest.mark.django_db
def test_br39_storekeeper_can_view_cost_reports(api: APIClient, report_perms) -> None:
    storekeeper = make_storekeeper()
    response = api.get("/api/v1/reports/gross-margin/", **_auth(storekeeper))
    assert response.status_code == 200
    assert "directions" in response.data
    assert "total_margin" in response.data
    assert isinstance(response.data["total_margin"], str)


@pytest.mark.django_db
def test_xlsx_export_orders_by_status(api: APIClient, report_perms) -> None:
    user = make_receptionist()
    order = RepairOrderFactory(status=OrderStatus.IN_REPAIR)
    works_service.add_work(
        order=order,
        work_type=WorkTypeFactory(price="250.00"),
        user=user,
    )

    json_resp = api.get("/api/v1/reports/orders-by-status/", **_auth(user))
    xlsx_resp = api.get(
        "/api/v1/reports/orders-by-status/?format=xlsx",
        **_auth(user),
    )
    assert json_resp.status_code == 200
    assert xlsx_resp.status_code == 200
    assert (
        xlsx_resp["Content-Type"]
        == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert "attachment" in xlsx_resp["Content-Disposition"]
    assert "orders-by-status.xlsx" in xlsx_resp["Content-Disposition"]

    wb = load_workbook(BytesIO(xlsx_resp.content))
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
    json_statuses = {row["status"] for row in json_resp.data["results"]}
    assert excel_statuses == json_statuses


@pytest.mark.django_db
def test_xlsx_cost_report_also_requires_view_cost(api: APIClient, report_perms) -> None:
    receptionist = make_receptionist()
    response = api.get(
        "/api/v1/reports/stock-balances/?format=xlsx",
        **_auth(receptionist),
    )
    assert response.status_code == 403
    assert response.data["rule"] == "BR-39"


@pytest.mark.django_db
def test_admin_stock_balances_json(api: APIClient, report_perms) -> None:
    admin = make_admin()
    response = api.get("/api/v1/reports/stock-balances/", **_auth(admin))
    assert response.status_code == 200
    assert "service_value_total" in response.data
    assert isinstance(response.data["service_value_total"], str)
    assert isinstance(response.data["results"], list)


@pytest.mark.django_db
def test_period_filters_accepted(api: APIClient, report_perms) -> None:
    user = make_receptionist()
    today = timezone.localdate().isoformat()
    response = api.get(
        f"/api/v1/reports/revenue/?date_from={today}&date_to={today}",
        **_auth(user),
    )
    assert response.status_code == 200
    assert response.data["cash_revenue"] == "0.00" or Decimal(response.data["cash_revenue"]) >= 0


@pytest.mark.django_db
def test_br40_reports_scope_technician_orders_in_json_and_xlsx(api: APIClient) -> None:
    from datetime import timedelta

    from tests.factories import DeviceFactory, make_technician

    technician = make_technician()
    client = ClientFactory()
    device = DeviceFactory(client=client)
    promised = timezone.now() - timedelta(days=1)
    own = RepairOrderFactory(
        client=client, device=device, technician=technician, promised_at=promised
    )
    RepairOrderFactory(client=client, device=device, promised_at=promised)
    RepairOrderFactory(client=client, technician=technician)

    url = "/api/v1/reports/client-repair-history/"
    params = {"client": client.pk, "device": device.pk}
    response = api.get(url, params, **_auth(technician))
    assert response.status_code == 200
    assert [row["order_id"] for row in response.data["results"]] == [own.pk]
    xlsx = api.get(url, {**params, "format": "xlsx"}, **_auth(technician))
    assert xlsx.status_code == 200
    sheet = load_workbook(BytesIO(xlsx.content)).active
    assert sheet.max_row == 2
    assert sheet["A2"].value == own.pk

    overdue = api.get("/api/v1/reports/overdue-orders/", **_auth(technician))
    assert overdue.status_code == 200
    assert [row["order_id"] for row in overdue.data["results"]] == [own.pk]


def test_xlsx_exports_strings_as_text() -> None:
    from apps.reports.services.export import workbook_bytes

    xlsx = workbook_bytes(title="Отчёт", headers=["Клиент"], rows=[["=1+1"]])
    cell = load_workbook(BytesIO(xlsx)).active["A2"]
    assert cell.value == "=1+1"
    assert cell.data_type == "s"


@pytest.mark.django_db
def test_loaners_xlsx_matches_filtered_json(api: APIClient, report_perms) -> None:
    user = make_admin()
    order = RepairOrderFactory()
    today = timezone.localdate()
    expected = LoanerIssueFactory(
        order=order,
        due_date=today - timedelta(days=1),
        deposit_amount="50.00",
    )
    LoanerIssueFactory(order=order, due_date=today + timedelta(days=1))
    LoanerIssueFactory(due_date=today - timedelta(days=1))
    url = "/api/v1/reports/loaners-on-hand/"
    params = {"client": order.client_id, "overdue": "true"}

    json = api.get(url, params, **_auth(user))
    xlsx = api.get(url, {**params, "format": "xlsx"}, **_auth(user))

    assert json.status_code == 200
    assert json.data["deposits_total"] == "50.00"
    assert [row["issue_id"] for row in json.data["results"]] == [expected.pk]
    assert xlsx.status_code == 200
    header, row = load_workbook(BytesIO(xlsx.content)).active.values
    assert row[header.index("issue_id")] == expected.pk
    assert row[header.index("deposit_amount")] == "50.00"


@pytest.mark.django_db
@pytest.mark.parametrize("output", ["json", "xlsx"])
def test_report_rejects_reversed_period(api, report_perms, output):
    result = api.get(
        "/api/v1/reports/orders-by-status/",
        {
            "date_from": "2026-03-02",
            "date_to": "2026-03-01",
            "format": output,
        },
        **_auth(make_receptionist()),
    )
    assert result.status_code == 400
    assert result.data["code"] == "validation_error"
    assert "date_to" in result.data["fields"]
