from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.common.idempotency import replayable
from apps.diagnostics import selectors
from apps.diagnostics.permissions import (
    CanAddendum,
    CanPublishDiagnosticTemplate,
    CanRecordApproval,
    CanWriteJournal,
)
from apps.diagnostics.serializers import (
    ApprovalSerializer,
    ApprovalWriteSerializer,
    AttachmentQuerySerializer,
    AttachmentWriteSerializer,
    DiagnosticAddendumSerializer,
    DiagnosticCreateSerializer,
    DiagnosticEditSerializer,
    DiagnosticRevisionSerializer,
    DiagnosticTemplateSerializer,
    DiagnosticTemplateWriteSerializer,
    EstimateChangeSerializer,
    OrderAttachmentSerializer,
)
from apps.diagnostics.services import approvals, files, journal
from apps.orders.permissions import CanUpdateOrder, CanViewOrder
from apps.orders.selectors import orders_visible_to


class OrderTechnicalView(generics.GenericAPIView):
    filter_backends = ()
    permission_classes = [CanViewOrder]
    write_permission = None

    def get_permissions(self):
        permissions = super().get_permissions()
        if self.request.method == "POST" and self.write_permission:
            permissions.append(self.write_permission())
        return permissions

    def get_order(self):
        return get_object_or_404(
            orders_visible_to(user=self.request.user), pk=self.kwargs["order_id"]
        )

    def list_rows(self, rows):
        return self.get_paginated_response(
            self.get_serializer(self.paginate_queryset(rows), many=True).data
        )

    def validated(self, serializer_class):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return dict(serializer.validated_data)

    def created(self, row):
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)


class DiagnosticTemplatesView(OrderTechnicalView):
    serializer_class = DiagnosticTemplateSerializer
    write_permission = CanPublishDiagnosticTemplate

    @extend_schema(responses=DiagnosticTemplateSerializer(many=True), tags=["diagnostics"])
    def get(self, request, order_id):
        return self.list_rows(selectors.templates_for(self.get_order()))

    @extend_schema(
        request=DiagnosticTemplateWriteSerializer,
        responses={201: DiagnosticTemplateSerializer},
        tags=["diagnostics"],
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        self.get_order()
        return self.created(
            journal.publish_template(
                user=request.user, data=self.validated(DiagnosticTemplateWriteSerializer)
            )
        )


class JournalView(OrderTechnicalView):
    serializer_class = DiagnosticRevisionSerializer
    write_permission = CanWriteJournal

    @extend_schema(responses=DiagnosticRevisionSerializer(many=True), tags=["diagnostics"])
    def get(self, request, order_id):
        return self.list_rows(selectors.latest_revisions(self.get_order()))

    @extend_schema(
        request=DiagnosticCreateSerializer,
        responses={201: DiagnosticRevisionSerializer},
        tags=["diagnostics"],
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        order = self.get_order()
        data = self.validated(DiagnosticCreateSerializer)
        return self.created(
            journal.create_entry(order=order, user=request.user, kind=data.pop("kind"), data=data)
        )


class JournalVersionsView(OrderTechnicalView):
    serializer_class = DiagnosticRevisionSerializer
    write_permission = CanWriteJournal

    @extend_schema(responses=DiagnosticRevisionSerializer(many=True), tags=["diagnostics"])
    def get(self, request, order_id, entry_id):
        order = self.get_order()
        get_object_or_404(order.diagnostic_entries, pk=entry_id)
        return self.list_rows(selectors.diagnostic_revisions(order).filter(entry_id=entry_id))

    @extend_schema(
        request=DiagnosticEditSerializer,
        responses={201: DiagnosticRevisionSerializer},
        tags=["diagnostics"],
    )
    @replayable(access="get_order")
    def post(self, request, order_id, entry_id):
        order = self.get_order()
        data = self.validated(DiagnosticEditSerializer)
        return self.created(
            journal.revise_entry(
                order=order,
                user=request.user,
                entry_id=entry_id,
                base_version=data.pop("base_version"),
                data=data,
            )
        )


class JournalAddendumView(OrderTechnicalView):
    serializer_class = DiagnosticRevisionSerializer
    write_permission = CanAddendum

    @extend_schema(
        request=DiagnosticAddendumSerializer,
        responses={201: DiagnosticRevisionSerializer},
        tags=["diagnostics"],
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        return self.created(
            journal.addendum(
                order=self.get_order(),
                user=request.user,
                **self.validated(DiagnosticAddendumSerializer),
            )
        )


class EstimateChangeView(OrderTechnicalView):
    serializer_class = EstimateChangeSerializer

    @extend_schema(responses=EstimateChangeSerializer(many=True), tags=["diagnostics"])
    def get(self, request, order_id):
        return self.list_rows(self.get_order().estimate_changes.select_related("author"))


class ApprovalView(OrderTechnicalView):
    serializer_class = ApprovalSerializer
    write_permission = CanRecordApproval

    @extend_schema(responses=ApprovalSerializer(many=True), tags=["diagnostics"])
    def get(self, request, order_id):
        return self.list_rows(selectors.approval_history(self.get_order()).select_related("author"))

    @extend_schema(
        request=ApprovalWriteSerializer, responses={201: ApprovalSerializer}, tags=["diagnostics"]
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        return self.created(
            approvals.record_approval(
                order=self.get_order(), user=request.user, **self.validated(ApprovalWriteSerializer)
            )
        )


class OrderAttachmentsView(OrderTechnicalView):
    serializer_class = OrderAttachmentSerializer
    write_permission = CanUpdateOrder
    parser_classes = [MultiPartParser]

    @extend_schema(
        parameters=[OpenApiParameter("revision", int)],
        responses=OrderAttachmentSerializer(many=True),
        tags=["diagnostics"],
    )
    def get(self, request, order_id):
        rows = self.get_order().technical_attachments.select_related("uploaded_by")
        query = AttachmentQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        if "revision" in query.validated_data:
            rows = rows.filter(revision_id=query.validated_data["revision"])
        if "kind" in query.validated_data:
            rows = rows.filter(kind=query.validated_data["kind"])
        if "protocol" in query.validated_data:
            rows = rows.filter(protocol_id=query.validated_data["protocol"])
        return self.list_rows(rows)

    @extend_schema(
        request={"multipart/form-data": AttachmentWriteSerializer},
        responses={201: OrderAttachmentSerializer},
        tags=["diagnostics"],
    )
    def post(self, request, order_id):
        order = self.get_order()
        data = self.validated(AttachmentWriteSerializer)
        return self.created(
            files.upload_attachment(
                order=order,
                user=request.user,
                upload=data["file"],
                kind=data["kind"],
                revision_id=data.get("revision"),
                item_code=data.get("item_code", ""),
                source=data.get("source", ""),
            )
        )


class OrderAttachmentDownloadView(OrderTechnicalView):
    serializer_class = OrderAttachmentSerializer

    @extend_schema(
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=["diagnostics"]
    )
    def get(self, request, order_id, attachment_id):
        attachment = get_object_or_404(self.get_order().technical_attachments, pk=attachment_id)
        try:
            stream = files.attachment_path(attachment.storage_key).open("rb")
        except FileNotFoundError:
            return Response(status=status.HTTP_404_NOT_FOUND)
        response = FileResponse(
            stream,
            as_attachment=True,
            filename=attachment.filename,
            content_type=attachment.mime_type,
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
