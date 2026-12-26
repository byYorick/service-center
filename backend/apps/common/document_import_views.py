import json

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.document_import_fields import FORMATS
from apps.common.services.document_import import import_documents
from apps.warehouse.repair_catalog_views import CanManageRepairCatalog
from apps.warehouse.services.component_spreadsheets import read_upload, template_bytes


class OperationsImportKindSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=tuple(FORMATS))


class OperationsImportConfigSerializer(OperationsImportKindSerializer):
    mode = serializers.ChoiceField(choices=("inspect", "preview", "apply"))
    mapping = serializers.DictField(child=serializers.CharField(max_length=120), required=False)
    token = serializers.CharField(max_length=800, required=False)
    update_offers = serializers.BooleanField(default=False)

    def validate_mapping(self, value):
        if len(value) > 100 or any(len(key) > 120 for key in value):
            raise serializers.ValidationError("Допустимо сопоставить до 100 колонок.")
        return value


class OperationsImportUploadSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=180)
    config = serializers.CharField(max_length=30000)


class ImportIssueSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    message = serializers.CharField()


class ImportPreviewLineSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()
    action = serializers.CharField()
    details = serializers.CharField()


class OperationsImportReportSerializer(serializers.Serializer):
    headers = serializers.ListField(child=serializers.CharField())
    fields = serializers.ListField(child=serializers.CharField())
    total = serializers.IntegerField()
    required_fields = serializers.ListField(child=serializers.CharField())
    preview = ImportPreviewLineSerializer(many=True, default=list)
    applied = serializers.IntegerField()
    repeated = serializers.BooleanField()
    errors = ImportIssueSerializer(many=True)
    token = serializers.CharField(required=False)


class OperationsImportView(APIView):
    permission_classes = [CanManageRepairCatalog]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request=OperationsImportUploadSerializer, responses=OperationsImportReportSerializer
    )
    def post(self, request):
        upload = OperationsImportUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        try:
            config_json = json.loads(upload.validated_data["config"])
        except (ValueError, RecursionError) as exc:
            raise serializers.ValidationError(
                {"config": "Нужны настройки в формате JSON."}
            ) from exc
        config = OperationsImportConfigSerializer(data=config_json)
        config.is_valid(raise_exception=True)
        suffix, raw = read_upload(upload.validated_data["file"])
        fields = FORMATS[config.validated_data["kind"]]
        result = import_documents(
            suffix=suffix,
            raw=raw,
            config=config.validated_data,
            user=request.user,
            fields=fields,
        )
        return Response(
            OperationsImportReportSerializer(
                {
                    **result,
                    "fields": list(fields().fields),
                    "required_fields": [
                        key for key, field in fields().fields.items() if field.required
                    ],
                }
            ).data
        )


class OperationsImportTemplateView(APIView):
    permission_classes = [CanManageRepairCatalog]

    @extend_schema(parameters=[OperationsImportKindSerializer], responses=OpenApiTypes.BINARY)
    def get(self, request):
        form = OperationsImportKindSerializer(data=request.query_params)
        form.is_valid(raise_exception=True)
        kind = form.validated_data["kind"]
        response = HttpResponse(
            template_bytes(list(FORMATS[kind]().fields)),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        response["Content-Disposition"] = f'attachment; filename="{kind}-template.xlsx"'
        return response
