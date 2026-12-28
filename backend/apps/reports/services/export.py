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
    from apps.reports.selectors.operational import LoanersOnHandReport
    from apps.warehouse.selectors import ClientConsignmentReport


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


def export_loaners_on_hand(report: LoanersOnHandReport) -> bytes:
    return workbook_bytes(
        title="loaners-on-hand",
        headers=[
            "issue_id",
            "item_id",
            "inventory_no",
            "client_id",
            "client_name",
            "order_id",
            "order_number",
            "issued_at",
            "due_date",
            "deposit_amount",
            "overdue",
        ],
        rows=[
            (
                r.issue_id,
                r.item_id,
                r.inventory_no,
                r.client_id,
                r.client_name,
                r.order_id,
                r.order_number,
                r.issued_at.isoformat(),
                r.due_date.isoformat(),
                r.deposit_amount,
                r.overdue,
            )
            for r in report.rows
        ],
    )


def export_client_consignment(report: ClientConsignmentReport) -> bytes:
    headers = [
        "lot",
        "part",
        "part_article",
        "part_name",
        "opening",
        "receipts",
        "taken_for_repair",
        "issued_to_orders",
        "returned",
        "closing",
    ]
    return workbook_bytes(
        title="client-consignment",
        headers=headers,
        rows=[tuple(getattr(line, field) for field in headers) for line in report.lines],
    )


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
        report = loaners_on_hand(
            client_id=client.pk if client is not None else None,
            overdue_only=overdue_only,
            user=user,
        )
        return export_loaners_on_hand(report)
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
                ("order_discounts", data.order_discounts),
                ("document_total", data.document_total),
                ("cash_revenue", data.cash_revenue),
                ("cash_refunds", data.cash_refunds),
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
            headers=[
                "part_id",
                "article",
                "name",
                "quantity",
                "min_stock",
                "deficit",
                "available_quantity",
                "reserved_quantity",
                "available_deficit",
            ],
            rows=[
                (
                    r.part_id,
                    r.article,
                    r.name,
                    r.quantity,
                    r.min_stock,
                    r.deficit,
                    r.available_quantity,
                    r.reserved_quantity,
                    r.available_deficit,
                )
                for r in data
            ],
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
            headers=[
                "order_id",
                "number",
                "status",
                "device_id",
                "device_label",
                "accepted_at",
                "closed_at",
                "site_id",
                "site_name",
            ],
            rows=[
                (
                    r.order_id,
                    r.number,
                    r.status,
                    r.device_id,
                    r.device_label,
                    r.accepted_at.isoformat(),
                    r.closed_at.isoformat() if r.closed_at else None,
                    r.site_id,
                    r.site_name,
                )
                for r in data
            ],
        )
    if name == "client-consignment":
        if client is None:
            raise ValueError("client обязателен для client-consignment")
        data = client_consignment_statement(client=client, period=period, warehouse=warehouse)
        return export_client_consignment(data)
    raise ValueError(f"Неизвестный отчёт: {name}")
