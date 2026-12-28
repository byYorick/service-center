"""Сборщики контекста печатных форм. Суммы — только из селекторов слоёв 06–11."""

from __future__ import annotations

import base64
from datetime import datetime
from decimal import Decimal
from io import BytesIO
from typing import Any

from barcode.codex import Code128
from barcode.writer import SVGWriter
from django.db.models import Q, Sum
from django.utils import timezone

from apps.clients.models import Client, Warehouse
from apps.common.services.company_settings import get_company_settings
from apps.documents.models import CLOSURE_DOCUMENT_TYPE, DocumentType
from apps.documents.services.formatting import format_date
from apps.finance.models import CashKind, CashTransaction, Payment, PaymentKind
from apps.loaners.models import LoanerIssue
from apps.orders import selectors as order_selectors
from apps.orders.models import OrderPart, RepairOrder
from apps.printing.services import barcode as barcode_service
from apps.quality.models import TestProtocol
from apps.trade import selectors as trade_selectors
from apps.trade.models import Sale, SaleReturn, Teardown
from apps.warehouse import selectors as stock_selectors
from apps.warehouse.models import Inventory, MovementKind

_ZERO = Decimal("0.00")


def _company_block() -> dict[str, Any]:
    settings = get_company_settings()
    return {
        "name": settings.name,
        "phone": settings.phone,
        "address": settings.address,
        "storage_terms": settings.storage_terms,
        "default_warranty_days": settings.default_warranty_days,
        "loaner_obligations_text": settings.loaner_obligations_text,
    }


def _base_context(*, title: str, page_size: str, document_number: str) -> dict[str, Any]:
    return {
        "company": _company_block(),
        "title": title,
        "page_size": page_size,
        "document_number": document_number,
        "printed_at": timezone.now(),
    }


def _barcode_data_uri(code: str, *, with_text: bool = True) -> str:
    if not code:
        return ""
    buffer = BytesIO()
    Code128(code, writer=SVGWriter()).write(
        buffer,
        options={"module_height": 8.0, "quiet_zone": 1.0, "write_text": with_text},
    )
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/svg+xml;base64,{encoded}"


def suggested_document_type(*, closure_type: str) -> str | None:
    """Документ, предлагаемый при закрытии заказа (уровень 4 плана)."""
    return CLOSURE_DOCUMENT_TYPE.get(closure_type)


def acceptance_receipt_context(*, order: RepairOrder, act: bool = False) -> dict[str, Any]:
    order = (
        RepairOrder.objects.select_related("client", "device", "receptionist")
        .filter(pk=order.pk)
        .get()
    )
    ctx = _base_context(
        title=DocumentType.ACCEPTANCE_ACT.label if act else "Квитанция о приёме в ремонт",
        page_size="A4" if act else "A5",
        document_number=order.number,
    )
    barcode = order.barcode or barcode_service.encode(order)
    ctx.update(
        {
            "order": order,
            "client": order.client,
            "device": order.device,
            "device_label": order_selectors.device_label(device=order.device),
            "estimate": order.estimate,
            "barcode": barcode,
            "barcode_image": _barcode_data_uri(barcode, with_text=not act),
            "accepted_at": order.accepted_at,
            "promised_at": order.promised_at,
        }
    )
    return ctx


def work_act_context(*, order: RepairOrder) -> dict[str, Any]:
    order = (
        RepairOrder.objects.select_related("client", "device", "technician", "receptionist")
        .prefetch_related("works__work_type", "parts__lot__part", "parts__warehouse")
        .get(pk=order.pk)
    )
    totals = order_selectors.order_totals(order=order)
    money = order_selectors.order_money(order=order)

    own_parts: list[dict[str, Any]] = []
    consignment_parts: list[dict[str, Any]] = []
    for part in order.parts.all():
        line = {
            "name": part.lot.part.name,
            "article": part.lot.part.article,
            "unit": part.lot.part.unit,
            "quantity": part.quantity,
            "price": part.price,
            "line_total": part.quantity * part.price,
            "warehouse_name": part.warehouse.name,
            "is_consignment": part.is_consignment,
        }
        if part.is_consignment:
            consignment_parts.append(line)
        else:
            own_parts.append(line)

    works = [
        {
            "name": w.work_type.name,
            "quantity": w.quantity,
            "price": w.price,
            "discount": w.discount,
            "line_total": w.quantity * w.price - w.discount,
        }
        for w in order.works.all()
    ]

    ctx = _base_context(
        title="Акт выполненных работ",
        page_size="A4",
        document_number=order.number,
    )
    ctx.update(
        {
            "order": order,
            "client": order.client,
            "device_label": order_selectors.device_label(device=order.device),
            "works": works,
            "removed_components": order.removed_components.order_by("pk"),
            "own_parts": own_parts,
            "consignment_parts": consignment_parts,
            "works_total": totals.works_total,
            "parts_total": totals.parts_total,
            "loaner_total": totals.loaner_total,
            "discount": totals.discount,
            "total": totals.total,
            "paid": money.paid,
            "deposit_applied": money.deposit_applied,
            "debt": money.debt,
            "warranty_days": order.warranty_days,
            "closed_at": order.closed_at,
        }
    )
    return ctx


def loaner_issue_act_context(*, issue: LoanerIssue) -> dict[str, Any]:
    issue = LoanerIssue.objects.select_related(
        "item__part",
        "order__client",
        "order__device",
        "issued_by",
    ).get(pk=issue.pk)
    ctx = _base_context(
        title="Акт приёма-передачи подменной единицы",
        page_size="A4",
        document_number=f"ПМ-{issue.pk}",
    )
    company = ctx["company"]
    ctx.update(
        {
            "issue": issue,
            "item": issue.item,
            "order": issue.order,
            "client": issue.order.client,
            "deposit_amount": issue.deposit_amount,
            "due_date": issue.due_date,
            "condition": issue.item.get_condition_display(),
            "obligations_text": company["loaner_obligations_text"],
            "issued_at": issue.issued_at,
        }
    )
    return ctx


def loaner_return_act_context(*, issue: LoanerIssue) -> dict[str, Any]:
    issue = LoanerIssue.objects.select_related(
        "item__part",
        "order__client",
        "resolved_by",
    ).get(pk=issue.pk)
    # Возврат залога — касса deposit_out; зачёт — Payment deposit_applied.
    ref = f"loanerissue:{issue.pk}"
    deposit_refunded = CashTransaction.objects.filter(
        kind=CashKind.DEPOSIT_OUT,
        document_ref=ref,
    ).exists()
    deposit_applied = Payment.objects.filter(
        order=issue.order,
        kind=PaymentKind.DEPOSIT_APPLIED,
        cash_transaction__document_ref=ref,
    ).exists()

    ctx = _base_context(
        title="Акт возврата подменной единицы",
        page_size="A4",
        document_number=f"ПМВ-{issue.pk}",
    )
    ctx.update(
        {
            "issue": issue,
            "item": issue.item,
            "order": issue.order,
            "client": issue.order.client,
            "deposit_amount": issue.deposit_amount,
            "condition_on_return": issue.get_condition_on_return_display()
            or issue.condition_on_return,
            "deposit_refunded": deposit_refunded,
            "deposit_applied": deposit_applied,
            "resolved_at": issue.resolved_at,
            "comment": issue.comment,
        }
    )
    return ctx


def exchange_act_context(*, issue: LoanerIssue) -> dict[str, Any]:
    issue = LoanerIssue.objects.select_related(
        "item__part",
        "order__client",
        "order__device",
        "resolved_by",
    ).get(pk=issue.pk)
    order = issue.order
    totals = order_selectors.order_totals(order=order)
    money = order_selectors.order_money(order=order)
    exchange_price = issue.item.exchange_price
    deposit = issue.deposit_amount
    deposit_operations = CashTransaction.objects.filter(
        document_ref=f"loanerissue:{issue.pk}",
    ).aggregate(
        applied=Sum("amount", filter=Q(kind=CashKind.DEPOSIT_APPLIED), default=_ZERO),
        refunded=Sum("amount", filter=Q(kind=CashKind.DEPOSIT_OUT), default=_ZERO),
    )

    ctx = _base_context(
        title="Акт обмена",
        page_size="A4",
        document_number=f"ОБМ-{issue.pk}",
    )
    ctx.update(
        {
            "issue": issue,
            "item": issue.item,
            "order": order,
            "client": order.client,
            "device_label": order_selectors.device_label(device=order.device),
            "exchange_price": exchange_price,
            "deposit_amount": deposit,
            "deposit_applied": deposit_operations["applied"],
            "deposit_refunded": deposit_operations["refunded"],
            "loaner_total": totals.loaner_total,
            "order_total": totals.total,
            "paid": money.paid,
            "debt": money.debt,
            "settlement": exchange_price - deposit_operations["applied"],
            "resolved_at": issue.resolved_at,
        }
    )
    return ctx


def sale_receipt_context(*, sale: Sale) -> dict[str, Any]:
    sale = (
        Sale.objects.select_related("client", "created_by")
        .prefetch_related("items__lot__part", "payments")
        .get(pk=sale.pk)
    )
    totals = trade_selectors.sale_totals(sale=sale)
    items = [
        {
            "name": item.lot.part.name,
            "article": item.lot.part.article,
            "unit": item.lot.part.unit,
            "quantity": item.quantity,
            "price": item.price,
            "line_total": item.quantity * item.price,
        }
        for item in sale.items.all()
    ]
    payment = sale.payments.order_by("id").first()
    payment_method = payment.get_method_display() if payment is not None else ""

    ctx = _base_context(
        title="Товарный чек",
        page_size="A5",
        document_number=sale.number,
    )
    ctx.update(
        {
            "sale": sale,
            "client": sale.client,
            "items": items,
            "items_total": totals.items_total,
            "discount": totals.discount,
            "total": totals.total,
            "payment_method": payment_method,
            "date": sale.date,
        }
    )
    return ctx


def sale_return_waybill_context(*, sale_return: SaleReturn) -> dict[str, Any]:
    sale_return = (
        SaleReturn.objects.select_related("sale__client", "created_by")
        .prefetch_related("items__sale_item__lot__part")
        .get(pk=sale_return.pk)
    )
    items = []
    total = _ZERO
    for row in sale_return.items.all():
        sale_item = row.sale_item
        line_total = row.quantity * sale_item.price
        total += line_total
        items.append(
            {
                "name": sale_item.lot.part.name,
                "article": sale_item.lot.part.article,
                "unit": sale_item.lot.part.unit,
                "quantity": row.quantity,
                "price": sale_item.price,
                "line_total": line_total,
            }
        )

    refund = trade_selectors.sale_return_amount(sale_return=sale_return)
    ctx = _base_context(
        title="Накладная на возврат от покупателя",
        page_size="A5",
        document_number=f"ВЗВ-{sale_return.pk}",
    )
    ctx.update(
        {
            "sale_return": sale_return,
            "sale": sale_return.sale,
            "client": sale_return.sale.client,
            "items": items,
            "items_total": total,
            "discount": total - refund,
            "total": refund,
            "date": sale_return.date,
        }
    )
    return ctx


def _issued_consignment_lines(
    *,
    client: Client,
    period: tuple[datetime | None, datetime | None],
    warehouse: Warehouse | None,
) -> list[dict[str, Any]]:
    """Списания в заказы с привязкой к номеру заказа и оборудованию."""
    date_from, date_to = period
    qs = stock_selectors.client_movements(client=client, warehouse=warehouse).filter(
        kind=MovementKind.ORDER_OUT,
    )
    if date_from is not None:
        qs = qs.filter(created_at__gte=date_from)
    if date_to is not None:
        qs = qs.filter(created_at__lte=date_to)

    lines: list[dict[str, Any]] = []
    for movement in qs.select_related("lot__part", "warehouse"):
        order_part: OrderPart | None = None
        ref = movement.document_ref or ""
        if ref.startswith("orderpart:"):
            try:
                op_id = int(ref.split(":", 1)[1])
            except ValueError:
                op_id = 0
            order_part = (
                OrderPart.objects.select_related("order__device", "order").filter(pk=op_id).first()
            )
        order = order_part.order if order_part else None
        lines.append(
            {
                "part_article": movement.lot.part.article,
                "part_name": movement.lot.part.name,
                "quantity": abs(movement.quantity),
                "unit": movement.lot.part.unit,
                "warehouse_name": movement.warehouse.name,
                "order_number": order.number if order else "",
                "device_label": (
                    order_selectors.device_label(device=order.device) if order else ""
                ),
                "created_at": movement.created_at,
            }
        )
    return lines


def consignment_usage_context(
    *,
    client: Client,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    warehouse: Warehouse | None = None,
) -> dict[str, Any]:
    report = stock_selectors.client_consignment_report(
        client=client,
        period=(date_from, date_to),
        warehouse=warehouse,
    )
    issued_lines = _issued_consignment_lines(
        client=client,
        period=(date_from, date_to),
        warehouse=warehouse,
    )
    warehouses = (
        [warehouse]
        if warehouse is not None
        else list(Warehouse.objects.filter(client=client).order_by("name"))
    )

    period_label = ""
    if date_from or date_to:
        period_label = (
            f"{format_date(date_from.date() if isinstance(date_from, datetime) else date_from)}"
            f" — "
            f"{format_date(date_to.date() if isinstance(date_to, datetime) else date_to)}"
        )

    ctx = _base_context(
        title="Отчёт об использовании давальческих материалов",
        page_size="A4",
        document_number=f"ДВЛ-{client.pk}",
    )
    ctx.update(
        {
            "client": client,
            "period_from": date_from,
            "period_to": date_to,
            "period_label": period_label,
            "warehouses": warehouses,
            "report": report,
            "lines": [
                {
                    "part_article": line.part_article,
                    "part_name": line.part_name,
                    "opening": line.opening,
                    "receipts": line.receipts,
                    "taken_for_repair": line.taken_for_repair,
                    "issued_to_orders": line.issued_to_orders,
                    "returned": line.returned,
                    "closing": line.closing,
                }
                for line in report.lines
            ],
            "issued_lines": issued_lines,
            "opening_balance": report.opening_balance,
            "closing_balance": report.closing_balance,
            "receipts": report.receipts,
            "issued_to_orders": report.issued_to_orders,
            "returned": report.returned,
            "taken_for_repair": report.taken_for_repair,
        }
    )
    return ctx


def client_stock_reconciliation_context(*, inventory: Inventory) -> dict[str, Any]:
    inventory = (
        Inventory.objects.select_related("warehouse__client", "created_by")
        .prefetch_related("items__lot__part", "items__owner")
        .get(pk=inventory.pk)
    )
    rows = []
    for item in inventory.items.all():
        rows.append(
            {
                "part_article": item.lot.part.article,
                "part_name": item.lot.part.name,
                "unit": item.lot.part.unit,
                "expected": item.expected_quantity,
                "actual": item.actual_quantity,
                "difference": item.difference,
            }
        )

    ctx = _base_context(
        title="Акт сверки остатков по складу клиента",
        page_size="A4",
        document_number=f"СВР-{inventory.pk}",
    )
    ctx.update(
        {
            "inventory": inventory,
            "warehouse": inventory.warehouse,
            "client": inventory.warehouse.client,
            "rows": rows,
            "date": inventory.date,
        }
    )
    return ctx


def teardown_act_context(*, teardown: Teardown) -> dict[str, Any]:
    teardown = (
        Teardown.objects.select_related(
            "source_lot__part",
            "source_loaner_item__part",
            "created_by",
        )
        .prefetch_related("items__part", "items__lot")
        .get(pk=teardown.pk)
    )
    if teardown.source_lot_id:
        donor_label = f"{teardown.source_lot.part.article} — {teardown.source_lot.part.name}"
    else:
        item = teardown.source_loaner_item
        donor_label = f"{item.inventory_no} — {item.part.name}"

    parts = []
    scrap = []
    for item in teardown.items.all():
        row = {
            "name": item.part.name,
            "article": item.part.article,
            "unit": item.part.unit,
            "quantity": item.quantity,
            "estimated_value": item.estimated_value,
            "allocated_cost": item.allocated_cost if item.allocated_cost is not None else _ZERO,
            "is_scrap": item.estimated_value == _ZERO,
        }
        if row["is_scrap"]:
            scrap.append(row)
        else:
            parts.append(row)

    ctx = _base_context(
        title="Акт разборки донора",
        page_size="A4",
        document_number=f"РЗБ-{teardown.pk}",
    )
    ctx.update(
        {
            "teardown": teardown,
            "donor_label": donor_label,
            "source_cost": teardown.source_cost,
            "parts": parts,
            "scrap": scrap,
            "date": teardown.date,
        }
    )
    return ctx


def document_context(*, document_type: str, obj: Any, **kwargs: Any) -> dict[str, Any]:
    """Единая точка сборки контекста по типу документа."""
    builders = {
        DocumentType.ACCEPTANCE_RECEIPT: lambda: acceptance_receipt_context(order=obj),
        DocumentType.ACCEPTANCE_ACT: lambda: acceptance_receipt_context(order=obj, act=True),
        DocumentType.WORK_ACT: lambda: work_act_context(order=obj),
        DocumentType.LOANER_ISSUE_ACT: lambda: loaner_issue_act_context(issue=obj),
        DocumentType.LOANER_RETURN_ACT: lambda: loaner_return_act_context(issue=obj),
        DocumentType.EXCHANGE_ACT: lambda: exchange_act_context(issue=obj),
        DocumentType.SALE_RECEIPT: lambda: sale_receipt_context(sale=obj),
        DocumentType.SALE_RETURN_WAYBILL: lambda: sale_return_waybill_context(sale_return=obj),
        DocumentType.CONSIGNMENT_USAGE_REPORT: lambda: consignment_usage_context(
            client=obj,
            date_from=kwargs.get("date_from"),
            date_to=kwargs.get("date_to"),
            warehouse=kwargs.get("warehouse"),
        ),
        DocumentType.CLIENT_STOCK_RECONCILIATION: lambda: client_stock_reconciliation_context(
            inventory=obj
        ),
        DocumentType.TEARDOWN_ACT: lambda: teardown_act_context(teardown=obj),
    }
    builder = builders.get(document_type)
    if builder is None:
        raise ValueError(f"Неизвестный тип документа: {document_type}")
    return builder()


__all__ = [
    "acceptance_receipt_context",
    "client_stock_reconciliation_context",
    "consignment_usage_context",
    "document_context",
    "exchange_act_context",
    "loaner_issue_act_context",
    "loaner_return_act_context",
    "sale_receipt_context",
    "sale_return_waybill_context",
    "suggested_document_type",
    "teardown_act_context",
    "work_act_context",
]


def technical_conclusion_context(*, protocol: TestProtocol) -> dict:
    snapshot = protocol.template_snapshot
    results = {row.item_code: row for row in protocol.results.all()}
    return {
        "title": "Техническое заключение",
        "page_size": "A4",
        "document_number": f"КК-{protocol.pk}",
        "printed_at": protocol.created_at,
        "equipment": protocol.equipment_label,
        "template_name": snapshot["name"],
        "version": snapshot["version"],
        "outcome": protocol.get_outcome_display(),
        "checks": [
            {
                "label": item["label"],
                "status": results[item["code"]].get_status_display()
                if item["code"] in results
                else "Не проведено",
            }
            for item in snapshot["items"]
        ],
    }
