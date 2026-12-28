from __future__ import annotations

from rest_framework import serializers

from apps.common.exceptions import BusinessRuleViolation
from apps.printing.models import LabelTemplate, PrintJob
from apps.printing.services import printers
from apps.printing.services.labels import PART_MEDIA


class PrintJobSerializer(serializers.ModelSerializer):
    user = serializers.IntegerField(source="user_id", read_only=True, allow_null=True)

    class Meta:
        model = PrintJob
        fields = (
            "id",
            "template",
            "object_ref",
            "payload_size",
            "copies",
            "status",
            "error",
            "user",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


def _validate_template(value: str) -> str:
    if value not in LabelTemplate.values:
        raise BusinessRuleViolation(
            "Неизвестный шаблон этикетки",
            code="invalid_label_template",
            rule="",
            fields={"template": ["Неизвестный шаблон"]},
        )
    return value


def _validate_copies(value: int) -> int:
    if value < 1 or value > 100:
        raise BusinessRuleViolation(
            "Число копий вне допустимого диапазона",
            code="invalid_copies",
            rule="",
            fields={"copies": ["Допустимо от 1 до 100"]},
        )
    return value


class LabelPrintSerializer(serializers.Serializer):
    template = serializers.CharField()
    object_id = serializers.IntegerField(min_value=1)
    copies = serializers.IntegerField(required=False, default=1)

    def validate_template(self, value: str) -> str:
        return _validate_template(value)

    def validate_copies(self, value: int) -> int:
        return _validate_copies(value)


class LabelPrintBatchItemSerializer(serializers.Serializer):
    template = serializers.CharField()
    object_id = serializers.IntegerField(min_value=1)
    copies = serializers.IntegerField(required=False, default=1)

    def validate_template(self, value: str) -> str:
        return _validate_template(value)

    def validate_copies(self, value: int) -> int:
        return _validate_copies(value)


class LabelPrintBatchSerializer(serializers.Serializer):
    items = LabelPrintBatchItemSerializer(many=True, allow_empty=False)


class LabelPreviewQuerySerializer(serializers.Serializer):
    template = serializers.CharField()
    object_id = serializers.IntegerField(min_value=1)

    def validate_template(self, value: str) -> str:
        return _validate_template(value)


class PrintJobBatchResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    results = PrintJobSerializer(many=True)


class PrinterCommandResultSerializer(serializers.Serializer):
    ok = serializers.BooleanField()
    device = serializers.CharField()
    detail = serializers.CharField(required=False)


class ScanResultSerializer(serializers.Serializer):
    type = serializers.ChoiceField(choices=LabelTemplate.choices)
    id = serializers.IntegerField()
    title = serializers.CharField()
    url = serializers.CharField()
    barcode = serializers.CharField()


class PrinterQueueSerializer(serializers.Serializer):
    name = serializers.CharField()
    driver = serializers.CharField(allow_blank=True)
    port = serializers.CharField(allow_blank=True)
    recommended = serializers.BooleanField()
    documents = serializers.BooleanField()


class PrinterSelectionSerializer(serializers.Serializer):
    queue = serializers.CharField(max_length=512, allow_blank=True, trim_whitespace=False)


class LabelOptionsSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(choices=printers.MODES)
    speed = serializers.IntegerField(min_value=printers.MIN_SPEED, max_value=printers.MAX_SPEED)
    density = serializers.IntegerField(
        min_value=printers.MIN_DENSITY, max_value=printers.MAX_DENSITY
    )


class LabelPrinterSelectionSerializer(PrinterSelectionSerializer):
    options = LabelOptionsSerializer(required=False)


class PrinterSettingsSerializer(PrinterSelectionSerializer):
    options = LabelOptionsSerializer()
    document_queue = serializers.CharField(allow_blank=True)
    windows = serializers.BooleanField()
    printers = PrinterQueueSerializer(many=True)
    detail = serializers.CharField(allow_blank=True)


class PartLabelLineSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=512)
    size = serializers.ChoiceField(choices=[22, 26, 28, 30, 34, 40])
    bold = serializers.BooleanField()
    align = serializers.ChoiceField(choices=["left", "center", "right"], required=False)


class PartLabelPreviewSerializer(serializers.Serializer):
    media = serializers.ChoiceField(choices=list(PART_MEDIA), default="30x20")
    lines = PartLabelLineSerializer(many=True, allow_empty=False, max_length=4)


class PartLabelPrintSerializer(PartLabelPreviewSerializer):
    copies = serializers.IntegerField(min_value=1, max_value=100)
    device = serializers.CharField(max_length=512, trim_whitespace=False, allow_blank=True)


class PartLabelImageSerializer(serializers.Serializer):
    png = serializers.CharField()
    device = serializers.CharField(allow_blank=True)


class LayoutLineSerializer(serializers.Serializer):
    field = serializers.RegexField(
        r"^(cell|article|name|specs|mpn|mark|none|custom|param\.[\w.-]+)$", max_length=128
    )
    size = serializers.ChoiceField(choices=[22, 26, 28, 30, 34, 40])
    bold = serializers.BooleanField()
    align = serializers.ChoiceField(choices=["left", "center", "right"], required=False)


class SharedLayoutSerializer(serializers.Serializer):
    category = serializers.IntegerField(source="category_id", min_value=1)
    purpose = serializers.ChoiceField(choices=["part", "address"])
    media = serializers.ChoiceField(choices=list(PART_MEDIA))
    lines = LayoutLineSerializer(many=True, min_length=4, max_length=4)


class PrintAddressSerializer(serializers.Serializer):
    lot_id = serializers.IntegerField()
    location_id = serializers.IntegerField()
    code = serializers.CharField(source="location__code")
    name = serializers.CharField(source="location__name")
    part = serializers.IntegerField(source="lot__part_id")
    category = serializers.IntegerField(source="lot__part__category_id", allow_null=True)
