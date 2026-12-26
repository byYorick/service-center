from __future__ import annotations

from base64 import b64encode
from io import BytesIO
from typing import Any

import django_filters
from django.db.models import QuerySet
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.common.filters import CreatedAtRangeFilter
from apps.common.idempotency import replayable
from apps.documents.services.render import render
from apps.loaners.models import LoanerItem
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.printing.models import PART_LABEL, TEST_LABEL, LabelTemplate, PrintJob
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
    LabelPrinterSelectionSerializer,
    LabelPrintSerializer,
    PartLabelImageSerializer,
    PartLabelPreviewSerializer,
    PartLabelPrintSerializer,
    PrinterCommandResultSerializer,
    PrinterSelectionSerializer,
    PrinterSettingsSerializer,
    PrintJobBatchResponseSerializer,
    PrintJobSerializer,
    ScanResultSerializer,
    SharedLayoutSerializer,
)
from apps.printing.services import barcode as barcode_service
from apps.printing.services import jobs as jobs_service
from apps.printing.services import labels as label_service
from apps.printing.services import printers
from apps.printing.services import tspl as tspl_service
from apps.printing.services.document_printer import print_pdf
from apps.warehouse.models import Part, StockLot, StorageLocation
from apps.warehouse.permissions import CanViewPart


class PrintJobFilter(CreatedAtRangeFilter):
    status = django_filters.CharFilter()
    template = django_filters.CharFilter()

    class Meta:
        model = PrintJob
        fields = ("status", "template", "date_from", "date_to")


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
        return title, f"/stock?warehouse={obj.pk}"
    if object_type == LabelTemplate.LOCATION:
        assert isinstance(obj, StorageLocation)
        return f"{obj.warehouse.code} / {obj.code}", f"/stock/locations/{obj.pk}"
    raise BusinessRuleViolation(
        "Неизвестный тип объекта сканирования",
        code="unknown_barcode",
        rule="BR-44",
        fields={},
        status_code=status.HTTP_404_NOT_FOUND,
    )


def _printer_result(error: str | None) -> Response:
    if error:
        return Response(
            {"ok": False, "detail": error, "device": tspl_service.printer_name()},
            status=status.HTTP_200_OK,
        )
    return Response({"ok": True, "device": tspl_service.printer_name()}, status=status.HTTP_200_OK)


@extend_schema(
    request=LabelPrintSerializer,
    responses={201: PrintJobSerializer},
    tags=["printing"],
)
class LabelPrintView(APIView):
    permission_classes: list[type[BasePermission]] = [CanPrintLabels]

    def prepare_label(self):
        serializer = LabelPrintSerializer(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        obj = load_label_object(
            template=data["template"],
            object_id=data["object_id"],
            user=self.request.user,
        )
        return data, obj

    @replayable(access="prepare_label")
    def post(self, request: Request) -> Response:
        data, obj = self.prepare_label()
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

    def prepare_batch(self):
        serializer = LabelPrintBatchSerializer(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        items: list[tuple[str, Any, int]] = []
        for item in serializer.validated_data["items"]:
            obj = load_label_object(
                template=item["template"],
                object_id=item["object_id"],
                user=self.request.user,
            )
            items.append((item["template"], obj, item["copies"]))
        return items

    @replayable(access="prepare_batch")
    def post(self, request: Request) -> Response:
        items = self.prepare_batch()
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
        if getattr(self, "swagger_fake_view", False):
            return PrintJob.objects.none()
        qs = PrintJob.objects.select_related("user")
        user = self.request.user
        if user.groups.filter(name="admin").exists():
            return qs
        return qs.filter(user=user)

    def prepare_retry(self) -> PrintJob:
        job = self.get_object()
        if job.template == PART_LABEL:
            for permission in (CanPrintLabels(), CanViewPart()):
                if not permission.has_permission(self.request, self):
                    raise PermissionDenied(permission.message)
            get_object_or_404(Part, pk=job.object_ref.partition(":")[2])
            return job
        if job.template == TEST_LABEL:
            if not CanManagePrinter().has_permission(self.request, self):
                raise PermissionDenied(CanManagePrinter.message)
            return job
        template, object_id = barcode_service.parse_object_ref(job.object_ref)
        load_label_object(template=template, object_id=object_id, user=self.request.user)
        return job

    @extend_schema(
        request=None,
        responses={200: PrintJobSerializer},
        tags=["printing"],
    )
    @action(detail=True, methods=["post"], url_path="retry")
    @replayable(access="prepare_retry")
    def retry(self, request: Request, pk: str | None = None) -> Response:
        job = self.prepare_retry()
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


class PrinterSettingsView(APIView):
    permission_classes: list[type[BasePermission]] = [CanManagePrinter]

    @extend_schema(responses={200: PrinterSettingsSerializer}, tags=["printing"])
    def get(self, request: Request) -> Response:  # noqa: ARG002
        return Response(printers.configuration())

    @extend_schema(
        request=LabelPrinterSelectionSerializer,
        responses={200: PrinterSettingsSerializer},
        tags=["printing"],
    )
    def put(self, request: Request) -> Response:
        serializer = LabelPrinterSelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            printers.save_queue(
                serializer.validated_data["queue"], options=serializer.validated_data.get("options")
            )
        )


@extend_schema(request=None, responses={200: PrinterCommandResultSerializer}, tags=["printing"])
class PrinterTestLabelView(APIView):
    permission_classes: list[type[BasePermission]] = [CanManagePrinter]

    @replayable()
    def post(self, request: Request) -> Response:
        job = jobs_service.print_test_label(user=request.user)
        return _printer_result(job.error)


class DocumentPrinterView(APIView):
    def get_permissions(self):
        return [IsAuthenticated()] if self.request.method == "GET" else [CanManagePrinter()]

    @extend_schema(responses={200: PrinterSelectionSerializer}, tags=["printing"])
    def get(self, request: Request) -> Response:  # noqa: ARG002
        return Response({"queue": printers.selected_queue(documents=True)})

    @extend_schema(
        request=PrinterSelectionSerializer,
        responses={200: PrinterSettingsSerializer},
        tags=["printing"],
    )
    def put(self, request: Request) -> Response:
        serializer = PrinterSelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(printers.save_queue(serializer.validated_data["queue"], documents=True))


@extend_schema(
    request=PrinterSelectionSerializer,
    responses={200: PrinterCommandResultSerializer},
    tags=["printing"],
)
class DocumentPrinterTestView(APIView):
    permission_classes = [CanManagePrinter]

    @replayable()
    def post(self, request: Request) -> Response:
        serializer = PrinterSelectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        queue = serializer.validated_data["queue"]
        pdf = render(
            template_name="documents/printer_test.html",
            context={
                "title": "Пробная страница",
                "printed_at": timezone.now(),
                "document_number": "Service Center",
                "queue": queue,
            },
        )
        return Response(print_pdf(pdf=pdf, expected_queue=queue))


class PartLabelPreviewView(APIView):
    permission_classes = [CanPrintLabels, CanViewPart]

    @extend_schema(
        request=PartLabelPreviewSerializer,
        responses={200: PartLabelImageSerializer},
        tags=["printing"],
    )
    def post(self, request: Request, part_id: int) -> Response:
        get_object_or_404(Part, pk=part_id)
        serializer = PartLabelPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        image = label_service.render_part_label(**serializer.validated_data)
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        return Response(
            {
                "png": b64encode(buffer.getvalue()).decode("ascii"),
                "device": tspl_service.configured_device(),
            }
        )


class PartLabelPrintView(APIView):
    permission_classes = [CanPrintLabels, CanViewPart]

    def check_part(self):
        return get_object_or_404(Part, pk=self.kwargs["part_id"])

    @extend_schema(
        request=PartLabelPrintSerializer, responses={201: PrintJobSerializer}, tags=["printing"]
    )
    @replayable(access="check_part")
    def post(self, request: Request, part_id: int) -> Response:
        self.check_part()
        serializer = PartLabelPrintSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = jobs_service.print_part_label(
            part_id=part_id, user=request.user, **serializer.validated_data
        )
        return Response(PrintJobSerializer(job).data, status=status.HTTP_201_CREATED)


class SharedLayoutsView(APIView):
    def get_permissions(self):
        return (
            [CanManagePrinter()]
            if self.request.method == "PUT"
            else [CanPrintLabels(), CanViewPart()]
        )

    @extend_schema(responses=SharedLayoutSerializer(many=True), tags=["printing"])
    def get(self, request):
        from apps.printing.models import SharedLayout

        return Response(SharedLayoutSerializer(SharedLayout.objects.all(), many=True).data)

    @extend_schema(
        request=SharedLayoutSerializer, responses=SharedLayoutSerializer, tags=["printing"]
    )
    def put(self, request):
        from apps.printing.services.layouts import publish
        from apps.warehouse.models import PartCategory

        serializer = SharedLayoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        category = get_object_or_404(PartCategory, pk=data.pop("category_id"), is_active=True)
        return Response(
            SharedLayoutSerializer(publish(category=category, user=request.user, **data)).data
        )
