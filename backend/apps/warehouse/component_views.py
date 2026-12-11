from __future__ import annotations

import io
import json

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.catalog import apply_catalog_active_filter
from apps.warehouse.component_selectors import component_detail
from apps.warehouse.component_serializers import (
    AttachmentSerializer,
    AttachmentUploadSerializer,
    CatalogUnitsSerializer,
    ComponentDetailSerializer,
    ComponentUpdateSerializer,
    ImportConfigSerializer,
    ImportReportSerializer,
    ImportUploadSerializer,
    ManufacturerSerializer,
    ManufacturerWriteSerializer,
    ParameterDefinitionSerializer,
    ParameterDefinitionWriteSerializer,
)
from apps.warehouse.models import Attachment, Manufacturer, Part, PartParameterDefinition
from apps.warehouse.permissions import CanEditPart, CanImportParts, CanViewPart
from apps.warehouse.services import (
    component_files,
    component_import,
    component_spreadsheets,
    components,
)
from apps.warehouse.services.component_parameters import create_definition, invalid


class CatalogRegistryViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    def get_permissions(self):
        if self.action == "create":
            return [CanViewPart(), CanEditPart()]
        return [CanViewPart()]


@extend_schema_view(list=extend_schema(tags=["components"]))
class ManufacturerViewSet(CatalogRegistryViewSet):
    queryset = Manufacturer.objects.all()
    serializer_class = ManufacturerSerializer
    search_fields = ("name",)

    @extend_schema(
        request=ManufacturerWriteSerializer,
        responses={201: ManufacturerSerializer},
        tags=["components"],
    )
    def create(self, request):
        serializer = ManufacturerWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        manufacturer = components.ensure_manufacturer(serializer.validated_data["name"])
        return Response(ManufacturerSerializer(manufacturer).data, status=status.HTTP_201_CREATED)


@extend_schema_view(list=extend_schema(tags=["components"]))
class ParameterDefinitionViewSet(CatalogRegistryViewSet):
    queryset = PartParameterDefinition.objects.all()
    serializer_class = ParameterDefinitionSerializer
    search_fields = ("code", "name")

    @extend_schema(
        request=ParameterDefinitionWriteSerializer,
        responses={201: ParameterDefinitionSerializer},
        tags=["components"],
    )
    def create(self, request):
        serializer = ParameterDefinitionWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        definition = create_definition(**serializer.validated_data)
        return Response(
            ParameterDefinitionSerializer(definition).data, status=status.HTTP_201_CREATED
        )


class PartComponentView(APIView):
    permission_classes = [CanViewPart, CanEditPart]

    def get_part(self, request, part_id):
        return get_object_or_404(
            apply_catalog_active_filter(Part.objects.all(), request), pk=part_id
        )

    @extend_schema(responses=ComponentDetailSerializer, tags=["components"])
    def get(self, request, part_id):
        return self.render(self.get_part(request, part_id))

    @extend_schema(
        request=ComponentUpdateSerializer,
        responses=ComponentDetailSerializer,
        tags=["components"],
    )
    def patch(self, request, part_id):
        part = self.get_part(request, part_id)
        serializer = ComponentUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        components.update_component(part_id=part.pk, data=serializer.validated_data)
        part.refresh_from_db()
        return self.render(part)

    @staticmethod
    def render(part):
        return Response(ComponentDetailSerializer(component_detail(part)).data)


class ComponentUnitsView(APIView):
    permission_classes = [CanViewPart]

    @extend_schema(responses=CatalogUnitsSerializer, tags=["components"])
    def get(self, request):
        return Response(CatalogUnitsSerializer({}).data)


class ComponentAttachmentUploadView(PartComponentView):
    parser_classes = [MultiPartParser]
    http_method_names = ["post", "options"]

    @extend_schema(
        request=AttachmentUploadSerializer,
        responses={201: AttachmentSerializer},
        tags=["components"],
    )
    def post(self, request, part_id):
        part = self.get_part(request, part_id)
        serializer = AttachmentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = component_files.upload_attachment(
            part_id=part.pk,
            user_id=request.user.pk,
            upload=serializer.validated_data["file"],
        )
        return Response(AttachmentSerializer(result).data, status=status.HTTP_201_CREATED)


class ComponentAttachmentDownloadView(PartComponentView):
    http_method_names = ["get", "head", "options"]

    @extend_schema(
        responses={(200, "application/octet-stream"): OpenApiTypes.BINARY},
        tags=["components"],
    )
    def get(self, request, part_id, attachment_id):
        part = self.get_part(request, part_id)
        attachment = get_object_or_404(Attachment, part=part, pk=attachment_id)
        try:
            stream = component_files.attachment_path(attachment.storage_key).open("rb")
        except FileNotFoundError:
            return Response(status=status.HTTP_404_NOT_FOUND)
        response = FileResponse(
            stream,
            as_attachment=True,
            filename=attachment.filename,
            content_type=attachment.mime_type,
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class ComponentImportView(APIView):
    permission_classes = [CanImportParts]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request=ImportUploadSerializer,
        responses={200: ImportReportSerializer, 400: ImportReportSerializer},
        tags=["components"],
    )
    def post(self, request):
        serializer = ImportUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            config = json.loads(serializer.validated_data["config"])
        except (ValueError, RecursionError) as exc:
            raise invalid("config", "Настройки импорта должны быть объектом JSON.") from exc
        settings = ImportConfigSerializer(data=config)
        settings.is_valid(raise_exception=True)
        suffix, raw = component_spreadsheets.read_upload(serializer.validated_data["file"])
        result = component_import.inspect_or_import(
            suffix=suffix,
            data=raw,
            config=settings.validated_data,
            user_id=request.user.pk,
        )
        failure = settings.validated_data["mode"] == "apply" and result["errors"]
        return Response(
            ImportReportSerializer(result).data,
            status=status.HTTP_400_BAD_REQUEST if failure else status.HTTP_200_OK,
        )


class ComponentImportTemplateView(APIView):
    permission_classes = [CanImportParts]

    @extend_schema(
        responses={
            (
                200,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ): OpenApiTypes.BINARY,
        },
        tags=["components"],
    )
    def get(self, request):
        codes = PartParameterDefinition.objects.order_by("code").values_list("code", flat=True)
        columns = [*component_spreadsheets.BASE_COLUMNS, *(f"param.{code}" for code in codes)]
        return FileResponse(
            io.BytesIO(component_spreadsheets.template_bytes(columns)),
            as_attachment=True,
            filename="component-catalog.xlsx",
        )
