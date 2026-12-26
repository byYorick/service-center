from __future__ import annotations

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.warehouse.location_serializers import StorageLocationSerializer
from apps.warehouse.models import (
    Attachment,
    Manufacturer,
    ParameterKind,
    PartParameterDefinition,
    PartParameterValue,
)
from apps.warehouse.services.component_parameters import UNITS, unit_choices


class ManufacturerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Manufacturer
        fields = ("id", "name")
        read_only_fields = fields


class ManufacturerWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)


class ParameterDefinitionSerializer(serializers.ModelSerializer):
    category_id = serializers.IntegerField(read_only=True, allow_null=True)
    compatible_units = serializers.SerializerMethodField()
    options = serializers.ListField(child=serializers.CharField(), read_only=True)

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_compatible_units(self, definition: PartParameterDefinition) -> list[str]:
        return unit_choices(definition.unit)

    class Meta:
        model = PartParameterDefinition
        fields = (
            "id",
            "code",
            "name",
            "kind",
            "unit",
            "compatible_units",
            "options",
            "category_id",
        )
        read_only_fields = fields


class ParameterDefinitionWriteSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=64)
    name = serializers.CharField(max_length=120)
    kind = serializers.ChoiceField(choices=ParameterKind.choices)
    unit = serializers.CharField(max_length=12, allow_blank=True, required=False, default="")
    options = serializers.ListField(
        child=serializers.CharField(max_length=120),
        required=False,
        default=list,
        max_length=100,
    )
    category_id = serializers.IntegerField(
        min_value=1,
        max_value=2**63 - 1,
        required=False,
        allow_null=True,
        default=None,
    )


class ParameterValueSerializer(serializers.ModelSerializer):
    definition = ParameterDefinitionSerializer()
    number = serializers.DecimalField(
        max_digits=27,
        decimal_places=15,
        allow_null=True,
        coerce_to_string=True,
        normalize_output=True,
    )
    range_end = serializers.DecimalField(
        max_digits=27,
        decimal_places=15,
        allow_null=True,
        coerce_to_string=True,
        normalize_output=True,
    )

    class Meta:
        model = PartParameterValue
        fields = (
            "definition",
            "number",
            "range_end",
            "text",
            "boolean",
            "source",
            "conditions",
            "confidence",
        )
        read_only_fields = fields


class ParameterValueWriteSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=64)
    remove = serializers.BooleanField(required=False)
    number = serializers.CharField(max_length=65, allow_null=True, required=False)
    range_end = serializers.CharField(max_length=65, allow_null=True, required=False)
    text = serializers.CharField(max_length=255, allow_blank=True, required=False)
    boolean = serializers.BooleanField(allow_null=True, required=False)
    unit = serializers.CharField(max_length=12, allow_blank=True, required=False)
    source = serializers.CharField(max_length=255, allow_blank=True, required=False)
    conditions = serializers.CharField(max_length=255, allow_blank=True, required=False)
    confidence = serializers.IntegerField(
        min_value=0,
        max_value=100,
        allow_null=True,
        required=False,
    )


class AttachmentSerializer(serializers.ModelSerializer):
    uploaded_by = serializers.IntegerField(source="uploaded_by_id", read_only=True)

    class Meta:
        model = Attachment
        fields = (
            "id",
            "filename",
            "mime_type",
            "size",
            "sha256",
            "version",
            "uploaded_by",
            "created_at",
        )
        read_only_fields = fields


@extend_schema_field(OpenApiTypes.BINARY)
class CatalogUploadFile(serializers.FileField):
    pass


class AttachmentUploadSerializer(serializers.Serializer):
    file = CatalogUploadFile(max_length=180)


class VendorCodeSerializer(serializers.Serializer):
    supplier_id = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    vendor_sku = serializers.CharField(max_length=128)


class VendorCodeDetailSerializer(VendorCodeSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)


class ComponentDetailSerializer(serializers.Serializer):
    vendor_codes = VendorCodeDetailSerializer(many=True)
    storage_locations = StorageLocationSerializer(many=True)
    manufacturer_id = serializers.IntegerField(allow_null=True)
    mpn = serializers.CharField()
    package = serializers.CharField()
    target_stock = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        allow_null=True,
        coerce_to_string=True,
    )
    markings = serializers.ListField(child=serializers.CharField())
    parameters = ParameterValueSerializer(many=True)
    definitions = ParameterDefinitionSerializer(many=True)
    attachments = AttachmentSerializer(many=True)


class ComponentUpdateSerializer(serializers.Serializer):
    manufacturer_id = serializers.IntegerField(
        min_value=1,
        max_value=2**63 - 1,
        allow_null=True,
        required=False,
    )
    mpn = serializers.CharField(max_length=128, allow_blank=True, required=False)
    package = serializers.CharField(max_length=80, allow_blank=True, required=False)
    target_stock = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        allow_null=True,
        required=False,
        coerce_to_string=True,
    )
    markings = serializers.ListField(
        child=serializers.CharField(max_length=80),
        max_length=30,
        required=False,
    )
    parameters = ParameterValueWriteSerializer(many=True, max_length=100, required=False)


class ComponentFilterSerializer(serializers.Serializer):
    with_stock = serializers.BooleanField(required=False)
    stock_status = serializers.ChoiceField(choices=["empty", "below_min"], required=False)
    available_only = serializers.BooleanField(required=False)
    stock_location = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)

    parameter = serializers.SlugField(required=False, max_length=64)
    parameter_min = serializers.CharField(required=False, max_length=65)
    parameter_max = serializers.CharField(required=False, max_length=65)
    parameter_unit = serializers.CharField(required=False, max_length=12)
    parameter_value = serializers.CharField(required=False, max_length=255)


class ImportConfigSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=("inspect", "preview", "apply"))
    mapping = serializers.DictField(child=serializers.CharField(max_length=120), required=False)
    update_fields = serializers.ListField(
        child=serializers.CharField(max_length=120),
        required=False,
        max_length=100,
    )
    token = serializers.CharField(required=False, max_length=800)

    def validate_mapping(self, value):
        if len(value) > 100 or any(len(key) > 120 for key in value):
            raise serializers.ValidationError("Допустимо не более 100 колонок.")
        return value


class ImportUploadSerializer(serializers.Serializer):
    file = CatalogUploadFile(max_length=180)
    config = serializers.CharField(max_length=30000)


class ImportRowErrorSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    sku = serializers.CharField(allow_blank=True)
    field = serializers.CharField(allow_blank=True)
    message = serializers.CharField()


class ImportPreviewRowSerializer(serializers.Serializer):
    row = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()
    action = serializers.CharField()
    fields = serializers.ListField(child=serializers.CharField())


class ImportReportSerializer(serializers.Serializer):
    preview = ImportPreviewRowSerializer(many=True)
    headers = serializers.ListField(child=serializers.CharField())
    available_fields = serializers.ListField(child=serializers.CharField())
    total = serializers.IntegerField()
    created = serializers.IntegerField()
    updated = serializers.IntegerField()
    unchanged = serializers.IntegerField()
    errors = ImportRowErrorSerializer(many=True)
    token = serializers.CharField(required=False)


class CatalogUnitsSerializer(serializers.Serializer):
    units = serializers.ListField(
        child=serializers.ChoiceField(choices=list(UNITS)),
        default=lambda: list(UNITS),
    )
