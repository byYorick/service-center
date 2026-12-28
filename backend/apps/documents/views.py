"""API печатных форм PDF (слой 13). Тонкие views → documents.services.render (AR-01, AR-19)."""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Client, Warehouse, WarehouseKind
from apps.common.dates import parse_query_boundary
from apps.common.exceptions import BusinessRuleViolation
from apps.common.idempotency import replayable
from apps.documents.models import DocumentType
from apps.documents.permissions import CanAccessDocumentType, CanViewSuggestedDocument
from apps.documents.serializers import (
    ConsignmentUsageQuerySerializer,
    SuggestedDocumentQuerySerializer,
    SuggestedDocumentSerializer,
)
from apps.documents.services.context import document_context, suggested_document_type
from apps.documents.services.render import render, render_document
from apps.loaners.models import LoanerIssue, LoanerResolution
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.printing.serializers import PrinterCommandResultSerializer, PrinterSelectionSerializer
from apps.printing.services.document_printer import print_pdf
from apps.quality.models import TestProtocol
from apps.trade.models import Sale, SaleReturn, Teardown
from apps.warehouse.models import Inventory
from apps.warehouse.permissions import user_can_view_cost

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

_COST_DOCUMENT_TYPES = frozenset({DocumentType.TEARDOWN_ACT})

_LOANER_RESOLUTION_REQUIRED: dict[str, str] = {
    DocumentType.LOANER_RETURN_ACT: LoanerResolution.RETURNED,
    DocumentType.EXCHANGE_ACT: LoanerResolution.EXCHANGED,
}


def _pdf_response(*, pdf: bytes, document_type: str, object_id: int) -> HttpResponse:
    filename = f"{document_type}-{object_id}.pdf"
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{filename}"'
    if document_type == DocumentType.TECHNICAL_CONCLUSION:
        response["Cache-Control"] = "private, no-store"
    return response


def _mask_teardown_cost(ctx: dict[str, Any]) -> None:
    """BR-39: без view_cost себестоимость в PDF не показывается."""
    ctx["show_cost"] = False
    ctx["source_cost"] = None
    for row in ctx.get("parts") or []:
        row["allocated_cost"] = None
    for row in ctx.get("scrap") or []:
        row["allocated_cost"] = None


def _ensure_loaner_state(*, document_type: str, issue: LoanerIssue) -> None:
    required = _LOANER_RESOLUTION_REQUIRED.get(document_type)
    if required is None:
        return
    if issue.resolution != required:
        raise BusinessRuleViolation(
            "Документ недоступен для текущего состояния выдачи подмены",
            code="invalid_document_state",
            rule="",
            fields={"resolution": [f"Ожидается {required}"]},
        )


def _ensure_client_inventory(*, inventory: Inventory) -> None:
    if inventory.warehouse.kind != WarehouseKind.CLIENT:
        raise BusinessRuleViolation(
            "Сверка остатков доступна только для склада клиента",
            code="not_client_warehouse",
            rule="",
            fields={"warehouse": ["Склад должен быть складом клиента"]},
        )


def _load_order(*, object_id: int, user) -> RepairOrder:
    order = order_selectors.get_order_for_user(order_id=object_id, user=user)
    if order is None:
        raise NotFound()
    return order


def _load_object(*, document_type: str, object_id: int, user) -> Any:
    """Загружает объект-основание; недоступный → 404 (как queryset)."""
    if document_type == DocumentType.TECHNICAL_CONCLUSION:
        protocol = (
            TestProtocol.objects.filter(
                pk=object_id,
                order__in=order_selectors.orders_visible_to(user=user),
            )
            .prefetch_related("results")
            .first()
        )
        if protocol is None:
            raise NotFound()
        return protocol

    if document_type in (
        DocumentType.ACCEPTANCE_RECEIPT,
        DocumentType.ACCEPTANCE_ACT,
        DocumentType.WORK_ACT,
    ):
        return _load_order(object_id=object_id, user=user)

    if document_type in (
        DocumentType.LOANER_ISSUE_ACT,
        DocumentType.LOANER_RETURN_ACT,
        DocumentType.EXCHANGE_ACT,
    ):
        issue = LoanerIssue.objects.select_related("order", "item").filter(pk=object_id).first()
        if issue is None:
            raise NotFound()
        # Доступ к выдаче = доступ к заказу выдачи (BR-40 для мастера).
        if order_selectors.get_order_for_user(order_id=issue.order_id, user=user) is None:
            raise NotFound()
        _ensure_loaner_state(document_type=document_type, issue=issue)
        return issue

    if document_type == DocumentType.SALE_RECEIPT:
        sale = Sale.objects.filter(pk=object_id).first()
        if sale is None:
            raise NotFound()
        return sale

    if document_type == DocumentType.SALE_RETURN_WAYBILL:
        sale_return = SaleReturn.objects.filter(pk=object_id).first()
        if sale_return is None:
            raise NotFound()
        return sale_return

    if document_type == DocumentType.CONSIGNMENT_USAGE_REPORT:
        client = Client.objects.filter(pk=object_id).first()
        if client is None:
            raise NotFound()
        return client

    if document_type == DocumentType.CLIENT_STOCK_RECONCILIATION:
        inventory = Inventory.objects.select_related("warehouse").filter(pk=object_id).first()
        if inventory is None:
            raise NotFound()
        _ensure_client_inventory(inventory=inventory)
        return inventory

    if document_type == DocumentType.TEARDOWN_ACT:
        teardown = Teardown.objects.filter(pk=object_id).first()
        if teardown is None:
            raise NotFound()
        return teardown

    raise BusinessRuleViolation(
        "Неизвестный тип документа",
        code="unknown_document_type",
        rule="",
        fields={"type": [document_type]},
    )


def _consignment_extra(*, request: Request) -> dict[str, Any]:
    warehouse_raw = request.query_params.get("warehouse") or None
    warehouse_id: int | None
    if warehouse_raw is None:
        warehouse_id = None
    else:
        try:
            warehouse_id = int(warehouse_raw)
        except (TypeError, ValueError) as exc:
            raise BusinessRuleViolation(
                "Некорректный идентификатор склада",
                code="validation_error",
                rule="",
                fields={"warehouse": ["Ожидается целое число"]},
            ) from exc

    extra = {
        "date_from": parse_query_boundary(request.query_params.get("date_from"), field="date_from"),
        "date_to": parse_query_boundary(
            request.query_params.get("date_to"), field="date_to", end_of_day=True
        ),
        "warehouse": None,
    }
    serializer = ConsignmentUsageQuerySerializer(
        data={
            "date_from": extra["date_from"],
            "date_to": extra["date_to"],
            "warehouse": warehouse_id,
        }
    )
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    if data.get("warehouse") is not None:
        warehouse = Warehouse.objects.filter(pk=data["warehouse"]).first()
        if warehouse is None:
            raise NotFound()
        extra["warehouse"] = warehouse
    extra["date_from"] = data.get("date_from")
    extra["date_to"] = data.get("date_to")
    return extra


def _build_pdf(
    *,
    document_type: str,
    object_id: int,
    obj: Any,
    user,
    extra: dict[str, Any],
) -> bytes:
    """Единая точка WeasyPrint через documents.services.render (AR-19)."""
    if document_type == DocumentType.TECHNICAL_CONCLUSION:
        from apps.documents.services.context import technical_conclusion_context

        return render(
            template_name="documents/technical_conclusion.html",
            context=technical_conclusion_context(protocol=obj),
        )
    needs_cost_mask = document_type in _COST_DOCUMENT_TYPES and not user_can_view_cost(user)
    if not needs_cost_mask and document_type != DocumentType.CONSIGNMENT_USAGE_REPORT:
        return render_document(document_type=document_type, object_id=object_id)

    ctx = document_context(document_type=document_type, obj=obj, **extra)
    if needs_cost_mask:
        _mask_teardown_cost(ctx)
    else:
        ctx.setdefault("show_cost", True)
    template_name = _TEMPLATE_BY_TYPE[document_type]
    return render(template_name=template_name, context=ctx)


def _authorized_pdf(request: Request, document_type: str, object_id: int) -> bytes:
    if document_type not in DocumentType.values:
        raise BusinessRuleViolation(
            "Неизвестный тип документа",
            code="unknown_document_type",
            rule="",
            fields={"type": [document_type]},
        )

    extra: dict[str, Any] = {}
    if document_type == DocumentType.CONSIGNMENT_USAGE_REPORT:
        extra = _consignment_extra(request=request)

    obj = _load_object(document_type=document_type, object_id=object_id, user=request.user)
    return _build_pdf(
        document_type=document_type,
        object_id=object_id,
        obj=obj,
        user=request.user,
        extra=extra,
    )


_DOCUMENT_PARAMETERS = [
    OpenApiParameter(name="document_type", location=OpenApiParameter.PATH, type=str),
    OpenApiParameter(name="object_id", location=OpenApiParameter.PATH, type=int),
    OpenApiParameter(
        name="date_from",
        location=OpenApiParameter.QUERY,
        type=str,
        required=False,
    ),
    OpenApiParameter(
        name="date_to",
        location=OpenApiParameter.QUERY,
        type=str,
        required=False,
    ),
    OpenApiParameter(
        name="warehouse",
        location=OpenApiParameter.QUERY,
        type=int,
        required=False,
    ),
]


@extend_schema(
    parameters=_DOCUMENT_PARAMETERS,
    responses={
        200: OpenApiResponse(description="PDF печатной формы"),
    },
    tags=["documents"],
)
class DocumentPdfView(APIView):
    permission_classes: list[type[BasePermission]] = [CanAccessDocumentType]

    def perform_content_negotiation(self, request: Request, force: bool = False):
        # Ответ — сырой HttpResponse(application/pdf). Клиент шлёт Accept: application/pdf
        # (axios blob), а дефолтные renderer'ы DRF умеют только JSON → иначе 406.
        renderer = self.get_renderers()[0]
        return renderer, renderer.media_type

    def get(
        self,
        request: Request,
        document_type: str,
        object_id: int,
    ) -> HttpResponse:
        pdf = _authorized_pdf(request, document_type, object_id)
        return _pdf_response(pdf=pdf, document_type=document_type, object_id=object_id)


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="closure_type",
            location=OpenApiParameter.QUERY,
            type=str,
            required=False,
        ),
    ],
    responses={200: SuggestedDocumentSerializer},
    tags=["documents"],
)
class SuggestedDocumentView(APIView):
    """Тип документа, предлагаемый при закрытии заказа (closure_type → document_type)."""

    permission_classes: list[type[BasePermission]] = [CanViewSuggestedDocument]

    def get(self, request: Request) -> Response:
        serializer = SuggestedDocumentQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        closure_type = serializer.validated_data.get("closure_type") or ""
        doc_type = suggested_document_type(closure_type=closure_type)
        return Response({"document_type": doc_type})


@extend_schema(
    parameters=_DOCUMENT_PARAMETERS,
    request=PrinterSelectionSerializer,
    responses={200: PrinterCommandResultSerializer},
    tags=["documents"],
)
class DocumentPrintView(APIView):
    permission_classes: list[type[BasePermission]] = [CanAccessDocumentType]

    def check_document(self):
        return _load_object(
            document_type=self.kwargs["document_type"],
            object_id=self.kwargs["object_id"],
            user=self.request.user,
        )

    @replayable(access="check_document")
    def post(self, request: Request, document_type: str, object_id: int) -> Response:
        serializer = PrinterSelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        pdf = _authorized_pdf(request, document_type, object_id)
        return Response(print_pdf(pdf=pdf, expected_queue=serializer.validated_data["queue"]))
