"""Сериализация ответов отчётов: Decimal → строка (CS-13)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from rest_framework import serializers

from apps.reports.selectors import (
    AvgRepairTimeRow,
    BelowMinStockRow,
    CashReport,
    DashboardReport,
    GrossMarginReport,
    LoanersOnHandReport,
    OrdersByStatusRow,
    OverdueOrderRow,
    PartsConsumptionRow,
    PurchaseExpensesReport,
    RevenueBreakdown,
    StaleLotRow,
    StockBalancesReport,
    TechnicianOutputRow,
)
from apps.reports.selectors.clients import ClientRepairHistoryRow
from apps.warehouse.selectors import ClientConsignmentReport, ClientStockRow


def money_str(value: Decimal | None) -> str:
    if value is None:
        return "0.00"
    return f"{Decimal(str(value)):.2f}"


def qty_str(value: Decimal | None) -> str:
    if value is None:
        return "0.000"
    return f"{Decimal(str(value)):.3f}"


class ReportQuerySerializer(serializers.Serializer):
    """Общие query-параметры табличных отчётов."""

    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    format = serializers.ChoiceField(choices=("json", "xlsx"), required=False, default="json")
    client = serializers.IntegerField(required=False, min_value=1)
    warehouse = serializers.IntegerField(required=False, min_value=1)
    days = serializers.IntegerField(required=False, min_value=1, default=90)
    overdue = serializers.BooleanField(required=False, allow_null=True, default=None)
    device = serializers.IntegerField(required=False, min_value=1)
    site = serializers.IntegerField(required=False, min_value=1)

    def validate(self, attrs):
        if (
            attrs.get("date_from")
            and attrs.get("date_to")
            and attrs["date_from"] > attrs["date_to"]
        ):
            raise serializers.ValidationError(
                {"date_to": ["Дата окончания раньше начала периода."]}
            )
        return attrs


class DashboardTileSerializer(serializers.Serializer):
    key = serializers.CharField()
    title = serializers.CharField()
    value = serializers.CharField()
    href = serializers.CharField()


class DashboardReportSerializer(serializers.Serializer):
    tiles = DashboardTileSerializer(many=True)
    orders_in_progress = serializers.IntegerField()
    orders_ready = serializers.IntegerField()
    orders_overdue = serializers.IntegerField()
    revenue_today = serializers.CharField()
    loaners_on_hand = serializers.IntegerField()
    below_min_stock = serializers.IntegerField()


# --- Response serializers для OpenAPI / NamedReportView (CS-23) ---


class OrdersByStatusRowSerializer(serializers.Serializer):
    status = serializers.CharField()
    orders_count = serializers.IntegerField()
    works_total = serializers.CharField()
    parts_total = serializers.CharField()
    amount_total = serializers.CharField()


class OrdersByStatusReportSerializer(serializers.Serializer):
    results = OrdersByStatusRowSerializer(many=True)


class OverdueOrderRowSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    number = serializers.CharField()
    status = serializers.CharField()
    client_id = serializers.IntegerField()
    client_name = serializers.CharField()
    technician_id = serializers.IntegerField(allow_null=True)
    promised_at = serializers.DateTimeField()
    days_overdue = serializers.IntegerField()


class OverdueOrdersReportSerializer(serializers.Serializer):
    results = OverdueOrderRowSerializer(many=True)


class AvgRepairTimeRowSerializer(serializers.Serializer):
    device_kind = serializers.CharField()
    orders_count = serializers.IntegerField()
    avg_days = serializers.CharField()


class AvgRepairTimeReportSerializer(serializers.Serializer):
    results = AvgRepairTimeRowSerializer(many=True)


class TechnicianOutputRowSerializer(serializers.Serializer):
    technician_id = serializers.IntegerField()
    technician_name = serializers.CharField()
    orders_count = serializers.IntegerField()
    works_total = serializers.CharField()
    revenue_share = serializers.CharField()


class TechnicianOutputReportSerializer(serializers.Serializer):
    results = TechnicianOutputRowSerializer(many=True)


class LoanersOnHandRowSerializer(serializers.Serializer):
    issue_id = serializers.IntegerField()
    item_id = serializers.IntegerField()
    inventory_no = serializers.CharField()
    client_id = serializers.IntegerField()
    client_name = serializers.CharField()
    order_id = serializers.IntegerField()
    order_number = serializers.CharField()
    issued_at = serializers.DateTimeField()
    due_date = serializers.DateField()
    deposit_amount = serializers.CharField()
    overdue = serializers.BooleanField()


class LoanersOnHandReportSerializer(serializers.Serializer):
    deposits_total = serializers.CharField()
    results = LoanersOnHandRowSerializer(many=True)


class RevenueReportSerializer(serializers.Serializer):
    works = serializers.CharField()
    parts = serializers.CharField()
    exchange = serializers.CharField()
    sales = serializers.CharField()
    order_discounts = serializers.CharField()
    document_total = serializers.CharField()
    cash_refunds = serializers.CharField()
    cash_revenue = serializers.CharField()
    cash_repair = serializers.CharField()
    cash_sale = serializers.CharField()


class MarginDirectionRowSerializer(serializers.Serializer):
    direction = serializers.CharField()
    revenue = serializers.CharField()
    cost = serializers.CharField()
    margin = serializers.CharField()


class GrossMarginReportSerializer(serializers.Serializer):
    directions = MarginDirectionRowSerializer(many=True)
    total_revenue = serializers.CharField()
    total_cost = serializers.CharField()
    total_margin = serializers.CharField()


class CashPeriodReportSerializer(serializers.Serializer):
    revenue = serializers.CharField()
    revenue_by_kind = serializers.DictField(child=serializers.CharField())
    revenue_by_method = serializers.DictField(child=serializers.CharField())
    deposits_in = serializers.CharField()
    deposits_out = serializers.CharField()
    deposits_applied = serializers.CharField()
    deposits_on_hand = serializers.CharField()
    purchase_expenses = serializers.CharField()
    other_in = serializers.CharField()
    other_out = serializers.CharField()
    balance = serializers.CharField()


class PurchaseExpenseRowSerializer(serializers.Serializer):
    supplier_id = serializers.IntegerField()
    supplier_name = serializers.CharField()
    amount = serializers.CharField()


class PurchaseExpensesReportSerializer(serializers.Serializer):
    total = serializers.CharField()
    results = PurchaseExpenseRowSerializer(many=True)


class StockBalanceRowSerializer(serializers.Serializer):
    warehouse_id = serializers.IntegerField()
    warehouse_name = serializers.CharField()
    warehouse_kind = serializers.CharField()
    quantity = serializers.CharField()
    service_value = serializers.CharField()
    consignment_quantity = serializers.CharField()


class StockBalancesReportSerializer(serializers.Serializer):
    service_value_total = serializers.CharField()
    consignment_quantity_total = serializers.CharField()
    results = StockBalanceRowSerializer(many=True)


class BelowMinStockRowSerializer(serializers.Serializer):
    part_id = serializers.IntegerField()
    article = serializers.CharField()
    name = serializers.CharField()
    quantity = serializers.CharField()
    min_stock = serializers.CharField()
    deficit = serializers.CharField()
    available_quantity = serializers.CharField()
    reserved_quantity = serializers.CharField()
    available_deficit = serializers.CharField()


class BelowMinStockReportSerializer(serializers.Serializer):
    results = BelowMinStockRowSerializer(many=True)


class StaleLotRowSerializer(serializers.Serializer):
    lot_id = serializers.IntegerField()
    part_id = serializers.IntegerField()
    part_article = serializers.CharField()
    part_name = serializers.CharField()
    quantity = serializers.CharField()
    unit_cost = serializers.CharField()
    value = serializers.CharField()
    last_movement_at = serializers.DateTimeField()
    days_idle = serializers.IntegerField()


class StaleLotsReportSerializer(serializers.Serializer):
    results = StaleLotRowSerializer(many=True)


class PartsConsumptionRowSerializer(serializers.Serializer):
    part_id = serializers.IntegerField()
    article = serializers.CharField()
    name = serializers.CharField()
    repair_qty = serializers.CharField()
    sale_qty = serializers.CharField()
    total_qty = serializers.CharField()


class PartsConsumptionReportSerializer(serializers.Serializer):
    results = PartsConsumptionRowSerializer(many=True)


class ClientStockReportRowSerializer(serializers.Serializer):
    lot = serializers.IntegerField()
    warehouse_id = serializers.IntegerField()
    warehouse_name = serializers.CharField()
    warehouse_kind = serializers.CharField()
    part_id = serializers.IntegerField()
    part_article = serializers.CharField()
    part_name = serializers.CharField()
    quantity = serializers.CharField()


class ClientStockReportSerializer(serializers.Serializer):
    results = ClientStockReportRowSerializer(many=True)


class ClientRepairHistoryRowSerializer(serializers.Serializer):
    order_id = serializers.IntegerField()
    number = serializers.CharField()
    status = serializers.CharField()
    device_id = serializers.IntegerField()
    device_label = serializers.CharField()
    accepted_at = serializers.DateTimeField()
    closed_at = serializers.DateTimeField(allow_null=True)
    site_id = serializers.IntegerField(allow_null=True)
    site_name = serializers.CharField(allow_null=True)


class ClientRepairHistoryReportSerializer(serializers.Serializer):
    results = ClientRepairHistoryRowSerializer(many=True)


def serialize_dashboard(report: DashboardReport) -> dict[str, Any]:
    return {
        "tiles": [
            {
                "key": tile.key,
                "title": tile.title,
                "value": tile.value,
                "href": tile.href,
            }
            for tile in report.tiles
        ],
        "orders_in_progress": report.orders_in_progress,
        "orders_ready": report.orders_ready,
        "orders_overdue": report.orders_overdue,
        "revenue_today": money_str(report.revenue_today),
        "loaners_on_hand": report.loaners_on_hand,
        "below_min_stock": report.below_min_stock,
    }


def serialize_orders_by_status(rows: list[OrdersByStatusRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "status": row.status,
                "orders_count": row.orders_count,
                "works_total": money_str(row.works_total),
                "parts_total": money_str(row.parts_total),
                "amount_total": money_str(row.amount_total),
            }
            for row in rows
        ]
    }


def serialize_overdue_orders(rows: list[OverdueOrderRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "order_id": row.order_id,
                "number": row.number,
                "status": row.status,
                "client_id": row.client_id,
                "client_name": row.client_name,
                "technician_id": row.technician_id,
                "promised_at": row.promised_at,
                "days_overdue": row.days_overdue,
            }
            for row in rows
        ]
    }


def serialize_avg_repair_time(rows: list[AvgRepairTimeRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "device_kind": row.device_kind,
                "orders_count": row.orders_count,
                "avg_days": money_str(row.avg_days),
            }
            for row in rows
        ]
    }


def serialize_technician_output(rows: list[TechnicianOutputRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "technician_id": row.technician_id,
                "technician_name": row.technician_name,
                "orders_count": row.orders_count,
                "works_total": money_str(row.works_total),
                "revenue_share": str(row.revenue_share),
            }
            for row in rows
        ]
    }


def serialize_loaners_on_hand(report: LoanersOnHandReport) -> dict[str, Any]:
    return {
        "deposits_total": money_str(report.deposits_total),
        "results": [
            {
                "issue_id": row.issue_id,
                "item_id": row.item_id,
                "inventory_no": row.inventory_no,
                "client_id": row.client_id,
                "client_name": row.client_name,
                "order_id": row.order_id,
                "order_number": row.order_number,
                "issued_at": row.issued_at,
                "due_date": row.due_date,
                "deposit_amount": money_str(row.deposit_amount),
                "overdue": row.overdue,
            }
            for row in report.rows
        ],
    }


def serialize_revenue(data: RevenueBreakdown) -> dict[str, Any]:
    return {
        "works": money_str(data.works),
        "parts": money_str(data.parts),
        "exchange": money_str(data.exchange),
        "sales": money_str(data.sales),
        "order_discounts": money_str(data.order_discounts),
        "document_total": money_str(data.document_total),
        "cash_refunds": money_str(data.cash_refunds),
        "cash_revenue": money_str(data.cash_revenue),
        "cash_repair": money_str(data.cash_repair),
        "cash_sale": money_str(data.cash_sale),
    }


def serialize_gross_margin(report: GrossMarginReport) -> dict[str, Any]:
    return {
        "directions": [
            {
                "direction": row.direction,
                "revenue": money_str(row.revenue),
                "cost": money_str(row.cost),
                "margin": money_str(row.margin),
            }
            for row in report.directions
        ],
        "total_revenue": money_str(report.total_revenue),
        "total_cost": money_str(report.total_cost),
        "total_margin": money_str(report.total_margin),
    }


def serialize_cash(report: CashReport) -> dict[str, Any]:
    return {
        "revenue": money_str(report.revenue),
        "revenue_by_kind": {k: money_str(v) for k, v in report.revenue_by_kind.items()},
        "revenue_by_method": {k: money_str(v) for k, v in report.revenue_by_method.items()},
        "deposits_in": money_str(report.deposits_in),
        "deposits_out": money_str(report.deposits_out),
        "deposits_applied": money_str(report.deposits_applied),
        "deposits_on_hand": money_str(report.deposits_on_hand),
        "purchase_expenses": money_str(report.purchase_expenses),
        "other_in": money_str(report.other_in),
        "other_out": money_str(report.other_out),
        "balance": money_str(report.balance),
    }


def serialize_purchase_expenses(report: PurchaseExpensesReport) -> dict[str, Any]:
    return {
        "total": money_str(report.total),
        "results": [
            {
                "supplier_id": row.supplier_id,
                "supplier_name": row.supplier_name,
                "amount": money_str(row.amount),
            }
            for row in report.by_supplier
        ],
    }


def serialize_stock_balances(report: StockBalancesReport) -> dict[str, Any]:
    return {
        "service_value_total": money_str(report.service_value_total),
        "consignment_quantity_total": qty_str(report.consignment_quantity_total),
        "results": [
            {
                "warehouse_id": row.warehouse_id,
                "warehouse_name": row.warehouse_name,
                "warehouse_kind": row.warehouse_kind,
                "quantity": qty_str(row.quantity),
                "service_value": money_str(row.service_value),
                "consignment_quantity": qty_str(row.consignment_quantity),
            }
            for row in report.rows
        ],
    }


def serialize_below_min_stock(rows: list[BelowMinStockRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "part_id": row.part_id,
                "article": row.article,
                "name": row.name,
                "quantity": qty_str(row.quantity),
                "min_stock": qty_str(row.min_stock),
                "deficit": qty_str(row.deficit),
                "available_quantity": qty_str(row.available_quantity),
                "reserved_quantity": qty_str(row.reserved_quantity),
                "available_deficit": qty_str(row.available_deficit),
            }
            for row in rows
        ]
    }


def serialize_stale_lots(rows: list[StaleLotRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "lot_id": row.lot_id,
                "part_id": row.part_id,
                "part_article": row.part_article,
                "part_name": row.part_name,
                "quantity": qty_str(row.quantity),
                "unit_cost": money_str(row.unit_cost),
                "value": money_str(row.value),
                "last_movement_at": row.last_movement_at,
                "days_idle": row.days_idle,
            }
            for row in rows
        ]
    }


def serialize_parts_consumption(rows: list[PartsConsumptionRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "part_id": row.part_id,
                "article": row.article,
                "name": row.name,
                "repair_qty": qty_str(row.repair_qty),
                "sale_qty": qty_str(row.sale_qty),
                "total_qty": qty_str(row.total_qty),
            }
            for row in rows
        ]
    }


def serialize_client_stock(rows: list[ClientStockRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "lot": row.lot.pk,
                "warehouse_id": row.warehouse_id,
                "warehouse_name": row.warehouse_name,
                "warehouse_kind": row.warehouse_kind,
                "part_id": row.part_id,
                "part_article": row.part_article,
                "part_name": row.part_name,
                "quantity": qty_str(row.quantity),
            }
            for row in rows
        ]
    }


def serialize_client_repair_history(rows: list[ClientRepairHistoryRow]) -> dict[str, Any]:
    return {
        "results": [
            {
                "order_id": row.order_id,
                "number": row.number,
                "status": row.status,
                "device_id": row.device_id,
                "device_label": row.device_label,
                "accepted_at": row.accepted_at,
                "closed_at": row.closed_at,
                "site_id": row.site_id,
                "site_name": row.site_name,
            }
            for row in rows
        ]
    }


def serialize_client_consignment(report: ClientConsignmentReport) -> dict[str, Any]:
    return {
        "client": report.client,
        "period": {
            "from": report.period_from.isoformat() if report.period_from else None,
            "to": report.period_to.isoformat() if report.period_to else None,
        },
        "opening_balance": qty_str(report.opening_balance),
        "receipts": qty_str(report.receipts),
        "taken_for_repair": qty_str(report.taken_for_repair),
        "issued_to_orders": qty_str(report.issued_to_orders),
        "returned": qty_str(report.returned),
        "closing_balance": qty_str(report.closing_balance),
        "movements_sum": qty_str(report.movements_sum),
        "lines": [
            {
                "lot": line.lot,
                "part": line.part,
                "part_article": line.part_article,
                "part_name": line.part_name,
                "opening": qty_str(line.opening),
                "receipts": qty_str(line.receipts),
                "taken_for_repair": qty_str(line.taken_for_repair),
                "issued_to_orders": qty_str(line.issued_to_orders),
                "returned": qty_str(line.returned),
                "closing": qty_str(line.closing),
            }
            for line in report.lines
        ],
    }
