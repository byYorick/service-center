"""Выгрузка табличных отчётов в Excel (openpyxl)."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal
from io import BytesIO
from typing import TYPE_CHECKING, Any

from openpyxl import Workbook

from apps.reports.selectors import (
    avg_repair_time,
    below_min_stock,
    cash_report,
    client_consignment_statement,
    client_repair_history,
    client_stock,
    gross_margin,
    loaners_on_hand,
    orders_by_status,
    overdue_orders,
    parts_consumption,
    purchase_expenses,
    revenue,
    stale_lots,
    stock_balances,
    technician_output,
)
from apps.reports.selectors.common import ReportPeriod

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Client, Device, Warehouse


def _cell(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:.2f}" if value.as_tuple().exponent == -2 else str(value)
    return value


def workbook_bytes(*, title: str, headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31] or "report"
    for column, header in enumerate(headers, start=1):
        ws.cell(1, column, header).data_type = "s"
    for row_no, row in enumerate(rows, start=2):
        for column, value in enumerate(row, start=1):
            cell_value = _cell(value)
            cell = ws.cell(row_no, column, cell_value)
            if isinstance(cell_value, str):
                cell.data_type = "s"
    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def export_report_xlsx(
    *,
    name: str,
    period: ReportPeriod | None = None,
    client: Client | None = None,
    warehouse: Warehouse | None = None,
    days: int = 90,
    overdue_only: bool | None = None,
    device: Device | None = None,
    site_id: int | None = None,
    user: User | None = None,
) -> bytes:
    """Строит xlsx с той же структурой строк, что и JSON-селектор."""
    if name == "orders-by-status":
        data = orders_by_status(period=period)
        return workbook_bytes(
            title="orders-by-status",
            headers=["status", "orders_count", "works_total", "parts_total", "amount_total"],
            rows=[
                (r.status, r.orders_count, r.works_total, r.parts_total, r.amount_total)
                for r in data
            ],
        )
    if name == "overdue-orders":
        data = overdue_orders(user=user)
        return workbook_bytes(
            title="overdue-orders",
            headers=[
                "order_id",
                "number",
                "status",
                "client_id",
                "client_name",
                "promised_at",
                "days_overdue",
            ],
            rows=[
                (
                    r.order_id,
                    r.number,
                    r.status,
                    r.client_id,
                    r.client_name,
                    r.promised_at.isoformat(),
                    r.days_overdue,
                )
                for r in data
            ],
        )
    if name == "avg-repair-time":
        data = avg_repair_time(period=period)
        return workbook_bytes(
            title="avg-repair-time",
            headers=["device_kind", "orders_count", "avg_days"],
            rows=[(r.device_kind, r.orders_count, r.avg_days) for r in data],
        )
    if name == "technician-output":
        data = technician_output(period=period)
        return workbook_bytes(
            title="technician-output",
            headers=[
                "technician_id",
                "technician_name",
                "orders_count",
                "works_total",
                "revenue_share",
            ],
            rows=[
                (
                    r.technician_id,
                    r.technician_name,
                    r.orders_count,
                    r.works_total,
                    r.revenue_share,
                )
                for r in data
            ],
        )
    if name == "loaners-on-hand":
        data = loaners_on_hand(overdue_only=overdue_only, user=user)
        return workbook_bytes(
            title="loaners-on-hand",
            headers=[
                "issue_id",
                "inventory_no",
                "client_name",
                "order_number",
                "due_date",
                "deposit_amount",
                "overdue",
            ],
            rows=[
                (
                    r.issue_id,
                    r.inventory_no,
                    r.client_name,
                    r.order_number,
                    r.due_date.isoformat(),
                    r.deposit_amount,
                    r.overdue,
                )
                for r in data.rows
            ],
        )
    if name == "revenue":
        data = revenue(period=period)
        return workbook_bytes(
            title="revenue",
            headers=["metric", "amount"],
            rows=[
                ("works", data.works),
                ("parts", data.parts),
                ("exchange", data.exchange),
                ("sales", data.sales),
                ("document_total", data.document_total),
                ("cash_revenue", data.cash_revenue),
                ("cash_repair", data.cash_repair),
                ("cash_sale", data.cash_sale),
            ],
        )
    if name == "gross-margin":
        data = gross_margin(period=period)
        return workbook_bytes(
            title="gross-margin",
            headers=["direction", "revenue", "cost", "margin"],
            rows=[(d.direction, d.revenue, d.cost, d.margin) for d in data.directions]
            + [("total", data.total_revenue, data.total_cost, data.total_margin)],
        )
    if name == "cash":
        data = cash_report(period=period)
        return workbook_bytes(
            title="cash",
            headers=["metric", "amount"],
            rows=[
                ("revenue", data.revenue),
                ("deposits_in", data.deposits_in),
                ("deposits_out", data.deposits_out),
                ("deposits_applied", data.deposits_applied),
                ("deposits_on_hand", data.deposits_on_hand),
                ("purchase_expenses", data.purchase_expenses),
                ("other_in", data.other_in),
                ("other_out", data.other_out),
                ("balance", data.balance),
            ],
        )
    if name == "purchase-expenses":
        data = purchase_expenses(period=period)
        return workbook_bytes(
            title="purchase-expenses",
            headers=["supplier_id", "supplier_name", "amount"],
            rows=[(r.supplier_id, r.supplier_name, r.amount) for r in data.by_supplier],
        )
    if name == "stock-balances":
        data = stock_balances(warehouse=warehouse)
        return workbook_bytes(
            title="stock-balances",
            headers=[
                "warehouse_id",
                "warehouse_name",
                "quantity",
                "service_value",
                "consignment_quantity",
            ],
            rows=[
                (
                    r.warehouse_id,
                    r.warehouse_name,
                    r.quantity,
                    r.service_value,
                    r.consignment_quantity,
                )
                for r in data.rows
            ],
        )
    if name == "below-min-stock":
        data = below_min_stock(warehouse=warehouse)
        return workbook_bytes(
            title="below-min-stock",
            headers=["part_id", "article", "name", "quantity", "min_stock", "deficit"],
            rows=[(r.part_id, r.article, r.name, r.quantity, r.min_stock, r.deficit) for r in data],
        )
    if name == "stale-lots":
        data = stale_lots(days=days, warehouse=warehouse)
        return workbook_bytes(
            title="stale-lots",
            headers=[
                "lot_id",
                "part_article",
                "quantity",
                "unit_cost",
                "value",
                "days_idle",
            ],
            rows=[
                (
                    r.lot_id,
                    r.part_article,
                    r.quantity,
                    r.unit_cost,
                    r.value,
                    r.days_idle,
                )
                for r in data
            ],
        )
    if name == "parts-consumption":
        data = parts_consumption(period=period)
        return workbook_bytes(
            title="parts-consumption",
            headers=["part_id", "article", "repair_qty", "sale_qty", "total_qty"],
            rows=[(r.part_id, r.article, r.repair_qty, r.sale_qty, r.total_qty) for r in data],
        )
    if name == "client-stock":
        if client is None:
            raise ValueError("client обязателен для client-stock")
        data = client_stock(client=client, warehouse=warehouse)
        return workbook_bytes(
            title="client-stock",
            headers=[
                "lot_id",
                "warehouse_name",
                "part_article",
                "part_name",
                "quantity",
            ],
            rows=[
                (r.lot.pk, r.warehouse_name, r.part_article, r.part_name, r.quantity) for r in data
            ],
        )
    if name == "client-repair-history":
        if client is None:
            raise ValueError("client обязателен для client-repair-history")
        data = client_repair_history(client=client, device=device, site_id=site_id, user=user)
        return workbook_bytes(
            title="client-repair-history",
            headers=["order_id", "number", "status", "device_label", "accepted_at"],
            rows=[
                (r.order_id, r.number, r.status, r.device_label, r.accepted_at.isoformat())
                for r in data
            ],
        )
    if name == "client-consignment":
        if client is None:
            raise ValueError("client обязателен для client-consignment")
        data = client_consignment_statement(client=client, period=period, warehouse=warehouse)
        return workbook_bytes(
            title="client-consignment",
            headers=[
                "lot",
                "part_article",
                "opening",
                "receipts",
                "issued_to_orders",
                "returned",
                "closing",
            ],
            rows=[
                (
                    line.lot,
                    line.part_article,
                    line.opening,
                    line.receipts,
                    line.issued_to_orders,
                    line.returned,
                    line.closing,
                )
                for line in data.lines
            ],
        )
    raise ValueError(f"Неизвестный отчёт: {name}")
