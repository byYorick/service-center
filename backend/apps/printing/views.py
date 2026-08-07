from __future__ import annotations

from io import BytesIO
from typing import Any

import django_filters
from django.db.models import QuerySet
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.loaners.models import LoanerItem
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.printing.models import LabelTemplate, PrintJob
from apps.printing.permissions import (
    TEMPLATE_VIEW_PERMS,
    CanManagePrinter,
    CanPrintLabels,
    CanRetryPrintJob,
    CanScanBarcode,
    CanViewPrintJobs,
)
from apps.printing.serializers import (
    LabelPreviewQuerySerializer,
    LabelPrintBatchSerializer,
    LabelPrintSerializer,
    PrinterCommandResultSerializer,
    PrintJobBatchResponseSerializer,
    PrintJobSerializer,
    ScanResultSerializer,
)
from apps.printing.services import barcode as barcode_service
from apps.printing.services import jobs as jobs_service
from apps.printing.services import labels as label_service
from apps.printing.services import tspl as tspl_service
from apps.warehouse.models import StockLot


def _parse_created_boundary(raw: str | None, *, end_of_day: bool):
    if raw is None or raw == "":
        return None
    dt = parse_datetime(raw)
    if dt is not None:
        if timezone.is_naive(dt):
            return timezone.make_aware(dt, timezone.get_current_timezone())
        return dt
    day = parse_date(raw)
    if day is None:
        return None
    from datetime import datetime, time

    clock = time.max if end_of_day else time.min
    return timezone.make_aware(datetime.combine(day, clock), timezone.get_current_timezone())


class PrintJobFilter(django_filters.FilterSet):
    status = django_filters.CharFilter()
    template = django_filters.CharFilter()
    date_from = django_filters.CharFilter(method="filter_date_from")
    date_to = django_filters.CharFilter(method="filter_date_to")

    class Meta:
        model = PrintJob
        fields = ("status", "template", "date_from", "date_to")

    def filter_date_from(
        self,
        queryset: QuerySet[PrintJob],
        name: str,  # noqa: ARG002
        value: str,
    ) -> QuerySet[PrintJob]:
        boundary = _parse_created_boundary(value, end_of_day=False)
        if boundary is None:
            return queryset
        return queryset.filter(created_at__gte=boundary)

    def filter_date_to(
        self,
        queryset: QuerySet[PrintJob],
        name: str,  # noqa: ARG002
        value: str,
    ) -> QuerySet[PrintJob]:
        boundary = _parse_created_boundary(value, end_of_day=True)
        if boundary is None:
            return queryset
        return queryset.filter(created_at__lte=boundary)


def _user_has_template_view(user, template: str) -> bool:
    perm = TEMPLATE_VIEW_PERMS.get(template)
    if perm is None:
        return False
    return user.has_perm(perm)


def load_label_object(*, template: str, object_id: int, user) -> Any:
    """Загружает объект печати с проверкой прав на тип (и видимости заказа)."""
    if not _user_has_template_view(user, template):
        raise PermissionDenied("Недостаточно прав для доступа к объекту этикетки.")
    if template == LabelTemplate.ORDER:
        order = order_selectors.get_order_for_user(order_id=object_id, user=user)
        if order is None:
            if RepairOrder.objects.filter(pk=object_id).exists():
                raise PermissionDenied("Недостаточно прав для доступа к объекту этикетки.")
            raise BusinessRuleViolation(
                "Объект для печати не найден",
                code="unknown_barcode",
                rule="BR-44",
                fields={"object_id": ["Объект не существует"]},
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return order
    return barcode_service.load_by_ref(template=template, object_id=object_id)


def scan_title_and_url(*, obj: Any, object_type: str) -> tuple[str, str]:
    if object_type == LabelTemplate.ORDER:
        assert isinstance(obj, RepairOrder)
        return obj.number, f"/orders/{obj.pk}"
    if object_type == LabelTemplate.LOT:
        assert isinstance(obj, StockLot)
        article = obj.part.article if obj.part_id else ""
        title = f"{article} {obj.barcode}".strip()
        return title, f"/stock/lots/{obj.pk}"
    if object_type == LabelTemplate.LOANER_ITEM:
        assert isinstance(obj, LoanerItem)
        return obj.inventory_no, f"/loaners/{obj.pk}"
    if object_type == LabelTemplate.WAREHOUSE:
        assert isinstance(obj, Warehouse)
        title = obj.code or obj.name
        return title, f"/warehouses/{obj.pk}"
    raise BusinessRuleViolation(
        "Неизвестный тип объекта сканирования",
        code="unknown_barcode",
        rule="BR-44",
        fields={},
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _printer_result(error: str | None) -> Response:
    if error:
        return Response({"ok": False, "detail": error}, status=status.HTTP_200_OK)
    return Response({"ok": True}, status=status.HTTP_200_OK)


@extend_schema(
    request=LabelPrintSerializer,
    responses={201: PrintJobSerializer},
    tags=["printing"],
)
class LabelPrintView(APIView):
    permission_classes: list[type[BasePermission]] = [CanPrintLabels]

    def post(self, request: Request) -> Response:
        serializer = LabelPrintSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        obj = load_label_object(
            template=data["template"],
            object_id=data["object_id"],
            user=request.user,
        )
        job = jobs_service.print_label(
            template=data["template"],
            obj=obj,
            copies=data["copies"],
            user=request.user,
        )
        return Response(PrintJobSerializer(job).data, status=status.HTTP_201_CREATED)


@extend_schema(
    request=LabelPrintBatchSerializer,
    responses={201: PrintJobBatchResponseSerializer},
    tags=["printing"],
)
class LabelPrintBatchView(APIView):
    permission_classes: list[type[BasePermission]] = [CanPrintLabels]

    def post(self, request: Request) -> Response:
        serializer = LabelPrintBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        items: list[tuple[str, Any, int]] = []
        for item in serializer.validated_data["items"]:
            obj = load_label_object(
                template=item["template"],
                object_id=item["object_id"],
                user=request.user,
            )
            items.append((item["template"], obj, item["copies"]))
        jobs = jobs_service.print_batch(items=items, user=request.user)
        return Response(
            {"count": len(jobs), "results": PrintJobSerializer(jobs, many=True).data},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    parameters=[
        OpenApiParameter(name="template", required=True, type=str),
        OpenApiParameter(name="object_id", required=True, type=int),
    ],
    responses={
        200: OpenApiResponse(description="PNG-предпросмотр этикетки"),
    },
    tags=["printing"],
)
class LabelPreviewView(APIView):
    permission_classes: list[type[BasePermission]] = [CanPrintLabels]

    def get(self, request: Request) -> HttpResponse:
        serializer = LabelPreviewQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        obj = load_label_object(
            template=data["template"],
            object_id=data["object_id"],
            user=request.user,
        )
        image = label_service.render(template=data["template"], obj=obj)
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        response = HttpResponse(buffer.getvalue(), content_type="image/png")
        response["Content-Disposition"] = 'inline; filename="label-preview.png"'
        return response


@extend_schema_view(
    list=extend_schema(responses={200: PrintJobSerializer}, tags=["printing"]),
    retrieve=extend_schema(responses={200: PrintJobSerializer}, tags=["printing"]),
)
class PrintJobViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PrintJobSerializer
    filterset_class = PrintJobFilter
    ordering_fields = ("created_at", "id")
    ordering = ("-created_at", "-id")
    http_method_names = ["get", "post", "head", "options"]

    def get_permissions(self):
        if self.action == "retry":
            return [CanRetryPrintJob()]
        return [CanViewPrintJobs()]

    def get_queryset(self) -> QuerySet[PrintJob]:
        qs = PrintJob.objects.select_related("user")
        user = self.request.user
        if user.groups.filter(name="admin").exists():
            return qs
        return qs.filter(user=user)

    @extend_schema(
        request=None,
        responses={200: PrintJobSerializer},
        tags=["printing"],
    )
    @action(detail=True, methods=["post"], url_path="retry")
    def retry(self, request: Request, pk: str | None = None) -> Response:
        job = self.get_object()
        retried = jobs_service.retry_job(job=job, user=request.user)
        return Response(PrintJobSerializer(retried).data)


@extend_schema(
    request=None,
    responses={200: PrinterCommandResultSerializer},
    tags=["printing"],
)
class PrinterGapDetectView(APIView):
    permission_classes: list[type[BasePermission]] = [CanManagePrinter]

    def post(self, request: Request) -> Response:  # noqa: ARG002
        return _printer_result(tspl_service.gap_detect())


@extend_schema(
    request=None,
    responses={200: PrinterCommandResultSerializer},
    tags=["printing"],
)
class PrinterSelfTestView(APIView):
    permission_classes: list[type[BasePermission]] = [CanManagePrinter]

    def post(self, request: Request) -> Response:  # noqa: ARG002
        return _printer_result(tspl_service.self_test())


@extend_schema(
    responses={200: ScanResultSerializer},
    tags=["printing"],
)
class ScanView(APIView):
    permission_classes: list[type[BasePermission]] = [CanScanBarcode]

    def get(self, request: Request, code: str) -> Response:
        obj = barcode_service.resolve(code)
        object_type = barcode_service.object_type_of(obj)
        if not _user_has_template_view(request.user, object_type):
            raise BusinessRuleViolation(
                "Объект со штрихкодом не найден",
                code="unknown_barcode",
                rule="BR-44",
                fields={"code": ["Объект не существует"]},
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if object_type == LabelTemplate.ORDER:
            visible = order_selectors.get_order_for_user(order_id=int(obj.pk), user=request.user)
            if visible is None:
                raise BusinessRuleViolation(
                    "Объект со штрихкодом не найден",
                    code="unknown_barcode",
                    rule="BR-44",
                    fields={"code": ["Объект не существует"]},
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            obj = visible

        title, url = scan_title_and_url(obj=obj, object_type=object_type)
        barcode = getattr(obj, "barcode", "") or barcode_service.encode(obj)
        return Response(
            {
                "type": object_type,
                "id": obj.pk,
                "title": title,
                "url": url,
                "barcode": barcode,
            }
        )
