"""Единственная точка вызова WeasyPrint (AR-19)."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any

from django.template.loader import render_to_string
from weasyprint import HTML

from apps.clients.models import Client, Warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.documents.models import DocumentType
from apps.documents.services import context as document_contexts
from apps.loaners.models import LoanerIssue
from apps.orders.models import RepairOrder
from apps.trade.models import Sale, SaleReturn, Teardown
from apps.warehouse.models import Inventory

_TEMPLATE_BY_TYPE: dict[str, str] = {
    DocumentType.ACCEPTANCE_RECEIPT: "documents/acceptance_receipt.html",
    DocumentType.ACCEPTANCE_ACT: "documents/acceptance_act.html",
    DocumentType.WORK_ACT: "documents/work_act.html",
    DocumentType.LOANER_ISSUE_ACT: "documents/loaner_issue_act.html",
    DocumentType.LOANER_RETURN_ACT: "documents/loaner_return_act.html",
    DocumentType.EXCHANGE_ACT: "documents/exchange_act.html",
    DocumentType.SALE_RECEIPT: "documents/sale_receipt.html",
    DocumentType.SALE_RETURN_WAYBILL: "documents/sale_return_waybill.html",
    DocumentType.CONSIGNMENT_USAGE_REPORT: "documents/consignment_usage_report.html",
    DocumentType.CLIENT_STOCK_RECONCILIATION: "documents/client_stock_reconciliation.html",
    DocumentType.TEARDOWN_ACT: "documents/teardown_act.html",
}

_FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")


def render(*, template_name: str, context: dict[str, Any]) -> bytes:
    """Рендерит HTML-шаблон Django в PDF. Единственный вызов WeasyPrint."""
    if os.name == "nt":
        fonts = Path(os.environ["WINDIR"]) / "Fonts"
        context = {
            **context,
            "font_regular": (fonts / "arial.ttf").as_uri(),
            "font_bold": (fonts / "arialbd.ttf").as_uri(),
        }
    html = render_to_string(template_name, context)
    # base_url нужен для file:// шрифтов и относительных ресурсов.
    base = _FONT_DIR.as_uri() if _FONT_DIR.is_dir() else Path.cwd().as_uri()
    return HTML(string=html, base_url=base).write_pdf()


def render_document(
    *,
    document_type: str,
    object_id: int,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    warehouse_id: int | None = None,
) -> bytes:
    """Собирает контекст по типу и id, возвращает PDF."""
    obj, extra = _resolve_object(
        document_type=document_type,
        object_id=object_id,
        date_from=date_from,
        date_to=date_to,
        warehouse_id=warehouse_id,
    )
    ctx = document_contexts.document_context(
        document_type=document_type,
        obj=obj,
        **extra,
    )
    template_name = _TEMPLATE_BY_TYPE.get(document_type)
    if template_name is None:
        raise BusinessRuleViolation(
            "Неизвестный тип документа",
            code="unknown_document_type",
            rule="",
            fields={"type": [document_type]},
        )
    return render(template_name=template_name, context=ctx)


def _resolve_object(
    *,
    document_type: str,
    object_id: int,
    date_from: datetime | None,
    date_to: datetime | None,
    warehouse_id: int | None,
) -> tuple[Any, dict[str, Any]]:
    if document_type in (
        DocumentType.ACCEPTANCE_RECEIPT,
        DocumentType.ACCEPTANCE_ACT,
        DocumentType.WORK_ACT,
    ):
        return RepairOrder.objects.get(pk=object_id), {}

    if document_type in (
        DocumentType.LOANER_ISSUE_ACT,
        DocumentType.LOANER_RETURN_ACT,
        DocumentType.EXCHANGE_ACT,
    ):
        return LoanerIssue.objects.get(pk=object_id), {}

    if document_type == DocumentType.SALE_RECEIPT:
        return Sale.objects.get(pk=object_id), {}

    if document_type == DocumentType.SALE_RETURN_WAYBILL:
        return SaleReturn.objects.get(pk=object_id), {}

    if document_type == DocumentType.CONSIGNMENT_USAGE_REPORT:
        client = Client.objects.get(pk=object_id)
        warehouse = None
        if warehouse_id is not None:
            warehouse = Warehouse.objects.get(pk=warehouse_id)
        return client, {
            "date_from": date_from,
            "date_to": date_to,
            "warehouse": warehouse,
        }

    if document_type == DocumentType.CLIENT_STOCK_RECONCILIATION:
        return Inventory.objects.get(pk=object_id), {}

    if document_type == DocumentType.TEARDOWN_ACT:
        return Teardown.objects.get(pk=object_id), {}

    raise BusinessRuleViolation(
        "Неизвестный тип документа",
        code="unknown_document_type",
        rule="",
        fields={"type": [document_type]},
    )
