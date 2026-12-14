from hashlib import sha256
from io import BytesIO

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.filters import SearchFilter
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.common.idempotency import replayable
from apps.diagnostics.permissions import is_diagnostics_admin
from apps.diagnostics.views import OrderTechnicalView
from apps.knowledge.models import CaseState, RepairCase
from apps.knowledge.serializers import (
    CaseDraftSerializer,
    CaseFileSerializer,
    CaseFileWriteSerializer,
    CaseRevisionActionSerializer,
    CaseRevisionSerializer,
    RepairCaseSerializer,
    RepairCaseWriteSerializer,
)
from apps.knowledge.services import cases, files, revisions
from apps.orders.permissions import CanViewOrder
from apps.quality.permissions import CanManageQuality


class RepairCaseListView(generics.ListAPIView):
    serializer_class = RepairCaseSerializer
    permission_classes = [CanViewOrder]
    queryset = RepairCase.objects.select_related(
        "equipment_model", "equipment_revision", "fault_code", "part", "published_revision"
    )
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ("equipment_model", "equipment_revision", "fault_code", "part")
    search_fields = (
        "published_revision__symptom",
        "published_revision__cause",
        "published_revision__action",
        "published_revision__outcome",
        "equipment_model__name",
        "equipment_revision__code",
        "fault_code__code",
        "part__article",
        "published_revision__tags",
    )

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("include_retired") == "1" and is_diagnostics_admin(
            self.request.user
        ):
            return qs.filter(published_revision__isnull=False)
        return qs.filter(published_revision__state=CaseState.PUBLISHED)


class RepairCasePublishView(OrderTechnicalView):
    serializer_class = RepairCaseSerializer
    write_permission = CanManageQuality

    @extend_schema(
        request=RepairCaseWriteSerializer, responses={201: RepairCaseSerializer}, tags=["knowledge"]
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        return self.created(
            cases.publish_case(
                order=self.get_order(),
                user=request.user,
                content=self.validated(RepairCaseWriteSerializer),
            )
        )


class CaseRevisionView(generics.GenericAPIView):
    filter_backends = ()
    serializer_class = CaseRevisionSerializer
    permission_classes = [CanViewOrder]

    def get_permissions(self):
        if self.request.method == "POST":
            return [CanManageQuality()]
        return super().get_permissions()

    def case(self):
        qs = RepairCase.objects.all()
        if not is_diagnostics_admin(self.request.user):
            qs = qs.filter(published_revision__state=CaseState.PUBLISHED)
        return get_object_or_404(qs, pk=self.kwargs["case_id"])

    def rows(self):
        qs = self.case().revisions.prefetch_related("files")
        if not is_diagnostics_admin(self.request.user):
            qs = qs.filter(state=CaseState.PUBLISHED)
        return qs

    def revision(self):
        return get_object_or_404(self.rows(), pk=self.kwargs["revision_id"])

    @extend_schema(responses=CaseRevisionSerializer(many=True))
    def get(self, request, case_id):
        rows = self.paginate_queryset(self.rows())
        return self.get_paginated_response(self.get_serializer(rows, many=True).data)

    @extend_schema(request=CaseDraftSerializer, responses={201: CaseRevisionSerializer})
    @replayable(access="case")
    def post(self, request, case_id):
        serializer = CaseDraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = revisions.create_draft(
            case=self.case(), user=request.user, content=serializer.validated_data
        )
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)


class CaseRevisionActionView(CaseRevisionView):
    http_method_names = ["post", "options"]

    @extend_schema(request=CaseRevisionActionSerializer, responses=CaseRevisionSerializer)
    @replayable(access="revision")
    def post(self, request, case_id, revision_id):
        serializer = CaseRevisionActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = revisions.change_state(
            revision=self.revision(), user=request.user, **serializer.validated_data
        )
        return Response(self.get_serializer(row).data)


class CaseFileUploadView(CaseRevisionView):
    http_method_names = ["post", "options"]
    parser_classes = [MultiPartParser]
    serializer_class = CaseFileSerializer

    @extend_schema(request=CaseFileWriteSerializer, responses={201: CaseFileSerializer})
    def post(self, request, case_id, revision_id):
        serializer = CaseFileWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = files.upload_file(
            revision=self.revision(), user=request.user, **serializer.validated_data
        )
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)


class CaseFileDownloadView(CaseRevisionView):
    http_method_names = ["get", "head", "options"]

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request, case_id, revision_id, file_id):
        row = get_object_or_404(self.revision().files, pk=file_id)
        try:
            raw = files.path_for(row.storage_key).read_bytes()
        except FileNotFoundError as exc:
            raise Http404("Файл не найден.") from exc
        if sha256(raw).hexdigest() != row.sha256:
            raise Http404("Контрольная сумма файла не совпадает.")
        response = FileResponse(
            BytesIO(raw), as_attachment=True, filename=row.filename, content_type=row.mime_type
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response
