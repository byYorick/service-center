"""API отчётов: тонкие view — селекторы + export (AR-01, AR-13)."""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.clients.models import Client, Device, Warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.reports.permissions import CanViewReports
from apps.reports.selectors import (
    REPORT_NAMES,
    ReportPeriod,
    avg_repair_time,
    below_min_stock,
    cash_report,
    client_consignment_statement,
    client_repair_history,
    client_stock,
    dashboard,
    gross_margin,
    loaners_on_hand,
    orders_by_status,
    overdue_orders,
    parts_consumption,
    purchase_expenses,
    report_requires_view_cost,
    revenue,
    stale_lots,
    stock_balances,
    technician_output,
)
from apps.reports.serializers import (
    AvgRepairTimeReportSerializer,
    BelowMinStockReportSerializer,
    CashPeriodReportSerializer,
    ClientRepairHistoryReportSerializer,
    ClientStockReportSerializer,
    DashboardReportSerializer,
    GrossMarginReportSerializer,
    LoanersOnHandReportSerializer,
    OrdersByStatusReportSerializer,
    OverdueOrdersReportSerializer,
    PartsConsumptionReportSerializer,
    PurchaseExpensesReportSerializer,
    ReportQuerySerializer,
    RevenueReportSerializer,
    StaleLotsReportSerializer,
    StockBalancesReportSerializer,
    TechnicianOutputReportSerializer,
    serialize_avg_repair_time,
    serialize_below_min_stock,
    serialize_cash,
    serialize_client_consignment,
    serialize_client_repair_history,
    serialize_client_stock,
    serialize_dashboard,
    serialize_gross_margin,
    serialize_loaners_on_hand,
    serialize_orders_by_status,
    serialize_overdue_orders,
    serialize_parts_consumption,
    serialize_purchase_expenses,
    serialize_revenue,
    serialize_stale_lots,
    serialize_stock_balances,
    serialize_technician_output,
)
from apps.reports.services.export import export_report_xlsx
from apps.warehouse.permissions import user_can_view_cost
from apps.warehouse.serializers import ClientConsignmentReportSerializer

_CLIENT_REPORTS = frozenset({"client-stock", "client-repair-history", "client-consignment"})
_XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_REPORT_NAME_CHOICES = sorted(REPORT_NAMES)

_REPORT_QUERY_PARAMS = [
    OpenApiParameter(
        name="name",
        type=str,
        location=OpenApiParameter.PATH,
        required=True,
        enum=_REPORT_NAME_CHOICES,
    ),
    OpenApiParameter(name="date_from", type=str, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="date_to", type=str, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="format", type=str, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="client", type=int, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="warehouse", type=int, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="days", type=int, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="overdue", type=bool, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="device", type=int, location=OpenApiParameter.QUERY, required=False),
    OpenApiParameter(name="site", type=int, location=OpenApiParameter.QUERY, required=False),
]

_NAMED_REPORT_RESPONSE = PolymorphicProxySerializer(
    component_name="NamedReport",
    serializers=[
        OrdersByStatusReportSerializer,
        OverdueOrdersReportSerializer,
        AvgRepairTimeReportSerializer,
        TechnicianOutputReportSerializer,
        LoanersOnHandReportSerializer,
        RevenueReportSerializer,
        GrossMarginReportSerializer,
        CashPeriodReportSerializer,
        PurchaseExpensesReportSerializer,
        StockBalancesReportSerializer,
        BelowMinStockReportSerializer,
        StaleLotsReportSerializer,
        PartsConsumptionReportSerializer,
        ClientStockReportSerializer,
        ClientRepairHistoryReportSerializer,
        ClientConsignmentReportSerializer,
    ],
    resource_type_field_name=None,
)


def _period_from_query(validated: dict[str, Any]) -> ReportPeriod | None:
    date_from = validated.get("date_from")
    date_to = validated.get("date_to")
    if date_from is None and date_to is None:
        return None
    return ReportPeriod(date_from=date_from, date_to=date_to)


def _parse_query(request: Request) -> dict[str, Any]:
    serializer = ReportQuerySerializer(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def _ensure_view_cost(*, user, name: str) -> None:
    if report_requires_view_cost(name) and not user_can_view_cost(user):
        raise BusinessRuleViolation(
            "Отчёты с себестоимостью и маржой доступны только с правом view_cost",
            code="permission_denied",
            rule="BR-39",
            status_code=403,
        )


def _resolve_client(validated: dict[str, Any], *, name: str) -> Client | None:
    client_id = validated.get("client")
    if name in _CLIENT_REPORTS and client_id is None:
        raise BusinessRuleViolation(
            "Параметр client обязателен для клиентского отчёта",
            code="client_required",
            rule="",
        )
    if client_id is None:
        return None
    return get_object_or_404(Client, pk=client_id)


def _resolve_warehouse(validated: dict[str, Any]) -> Warehouse | None:
    warehouse_id = validated.get("warehouse")
    if warehouse_id is None:
        return None
    return get_object_or_404(Warehouse, pk=warehouse_id)


def _run_selector(
    *,
    name: str,
    period: ReportPeriod | None,
    client: Client | None,
    warehouse: Warehouse | None,
    days: int,
    overdue: bool | None,
    device: Device | None,
    site_id: int | None,
    user: User,
) -> Any:
    if name == "orders-by-status":
        return orders_by_status(period=period)
    if name == "overdue-orders":
        return overdue_orders(user=user)
    if name == "avg-repair-time":
        return avg_repair_time(period=period)
    if name == "technician-output":
        return technician_output(period=period)
    if name == "loaners-on-hand":
        return loaners_on_hand(overdue_only=overdue, user=user)
    if name == "revenue":
        return revenue(period=period)
    if name == "gross-margin":
        return gross_margin(period=period)
    if name == "cash":
        return cash_report(period=period)
    if name == "purchase-expenses":
        return purchase_expenses(period=period)
    if name == "stock-balances":
        return stock_balances(warehouse=warehouse)
    if name == "below-min-stock":
        return below_min_stock(warehouse=warehouse)
    if name == "stale-lots":
        return stale_lots(days=days, warehouse=warehouse)
    if name == "parts-consumption":
        return parts_consumption(period=period)
    if name == "client-stock":
        assert client is not None
        return client_stock(client=client, warehouse=warehouse)
    if name == "client-repair-history":
        assert client is not None
        return client_repair_history(client=client, device=device, site_id=site_id, user=user)
    if name == "client-consignment":
        assert client is not None
        return client_consignment_statement(client=client, period=period, warehouse=warehouse)
    raise BusinessRuleViolation(
        f"Неизвестный отчёт: {name}",
        code="unknown_report",
        rule="",
    )


def _serialize_report(name: str, data: Any) -> dict[str, Any]:
    serializers_map = {
        "orders-by-status": serialize_orders_by_status,
        "overdue-orders": serialize_overdue_orders,
        "avg-repair-time": serialize_avg_repair_time,
        "technician-output": serialize_technician_output,
        "loaners-on-hand": serialize_loaners_on_hand,
        "revenue": serialize_revenue,
        "gross-margin": serialize_gross_margin,
        "cash": serialize_cash,
        "purchase-expenses": serialize_purchase_expenses,
        "stock-balances": serialize_stock_balances,
        "below-min-stock": serialize_below_min_stock,
        "stale-lots": serialize_stale_lots,
        "parts-consumption": serialize_parts_consumption,
        "client-stock": serialize_client_stock,
        "client-repair-history": serialize_client_repair_history,
        "client-consignment": serialize_client_consignment,
    }
    return serializers_map[name](data)


def _xlsx_response(*, name: str, content: bytes) -> HttpResponse:
    response = HttpResponse(content, content_type=_XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
    return response


@extend_schema(
    responses={200: DashboardReportSerializer},
    tags=["reports"],
)
class DashboardReportView(APIView):
    """Агрегат плиток главной — один запрос вместо десяти."""

    permission_classes = [CanViewReports]

    def get(self, request: Request) -> Response:
        report = dashboard()
        return Response(serialize_dashboard(report))


@extend_schema(
    parameters=_REPORT_QUERY_PARAMS,
    responses={200: _NAMED_REPORT_RESPONSE},
    tags=["reports"],
)
class NamedReportView(APIView):
    """Табличный / сводный отчёт по имени; format=xlsx → Excel."""

    permission_classes = [CanViewReports]

    def perform_content_negotiation(self, request: Request, force: bool = False):
        # DRF по умолчанию трактует ?format= как выбор renderer → 404 на xlsx.
        # Здесь format=xlsx отдаём файлом во view (контракт слоя 14).
        if request.query_params.get("format") == "xlsx":
            renderer = self.get_renderers()[0]
            return renderer, renderer.media_type
        return super().perform_content_negotiation(request, force=force)

    def get(self, request: Request, name: str) -> Response | HttpResponse:
        if name not in REPORT_NAMES:
            raise BusinessRuleViolation(
                f"Неизвестный отчёт: {name}",
                code="unknown_report",
                rule="",
            )
        _ensure_view_cost(user=request.user, name=name)

        validated = _parse_query(request)
        period = _period_from_query(validated)
        client = _resolve_client(validated, name=name)
        warehouse = _resolve_warehouse(validated)
        days = int(validated.get("days") or 90)
        overdue = validated.get("overdue")
        device_id = validated.get("device")
        device = None
        if name == "client-repair-history" and device_id is not None:
            device = get_object_or_404(Device, pk=device_id, client=client)
        site_id = validated.get("site")
        fmt = validated.get("format") or "json"

        if fmt == "xlsx":
            content = export_report_xlsx(
                name=name,
                period=period,
                client=client,
                warehouse=warehouse,
                days=days,
                overdue_only=overdue,
                device=device,
                site_id=site_id,
                user=request.user,
            )
            return _xlsx_response(name=name, content=content)

        data = _run_selector(
            name=name,
            period=period,
            client=client,
            warehouse=warehouse,
            days=days,
            overdue=overdue,
            device=device,
            site_id=site_id,
            user=request.user,
        )
        return Response(_serialize_report(name, data))
