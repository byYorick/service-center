from decimal import Decimal

from rest_framework import serializers

from apps.diagnostics.models import (
    ApprovalChannel,
    ApprovalDecision,
    AttachmentKind,
    CaptureSource,
    DiagnosticResult,
    DiagnosticRevision,
    DiagnosticTemplate,
    EntryKind,
    EstimateChange,
    Measurement,
    OrderAttachment,
    RepairApproval,
)
from apps.warehouse.models import Part


class DiagnosticTemplateWriteSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=48)
    name = serializers.CharField(max_length=128)
    equipment_kind = serializers.CharField(max_length=128, required=False, allow_blank=True)
    check_type = serializers.CharField(max_length=128, required=False, allow_blank=True)
    conditions = serializers.CharField(max_length=500, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=500, required=False, allow_blank=True)


class DiagnosticTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = DiagnosticTemplate
        fields = (
            "id",
            "code",
            "name",
            "equipment_kind",
            "version",
            "check_type",
            "conditions",
            "reference",
        )
        read_only_fields = fields


class MeasurementSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=128)
    actual = serializers.DecimalField(
        max_digits=18, decimal_places=6, coerce_to_string=True, required=False, allow_null=True
    )

    class Meta:
        model = Measurement
        fields = ("id", "name", "actual", "unit", "expected")


class DiagnosticRevisionSerializer(serializers.ModelSerializer):
    entry_id = serializers.IntegerField(read_only=True)
    kind = serializers.ChoiceField(source="entry.kind", choices=EntryKind.choices, read_only=True)
    author_name = serializers.CharField(source="author.full_name", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True, allow_null=True)
    measurements = MeasurementSerializer(many=True, read_only=True)
    template_name = serializers.CharField(source="template.name", allow_null=True, read_only=True)
    template_version = serializers.IntegerField(
        source="template.version", allow_null=True, read_only=True
    )

    class Meta:
        model = DiagnosticRevision
        fields = (
            "id",
            "entry_id",
            "kind",
            "version",
            "author_name",
            "created_at",
            "part",
            "part_article",
            "functional_block",
            "position",
            "check_type",
            "conditions",
            "reference",
            "result",
            "text",
            "reason",
            "measurements",
            "template_name",
            "template_version",
        )
        read_only_fields = fields


class DiagnosticWriteSerializer(serializers.Serializer):
    part = serializers.PrimaryKeyRelatedField(
        queryset=Part.objects.all(), required=False, allow_null=True
    )
    functional_block = serializers.CharField(max_length=128, required=False, allow_blank=True)
    position = serializers.CharField(max_length=64, required=False, allow_blank=True)
    check_type = serializers.CharField(max_length=128, required=False, allow_blank=True)
    conditions = serializers.CharField(max_length=500, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=500, required=False, allow_blank=True)
    result = serializers.ChoiceField(choices=DiagnosticResult.choices, required=False)
    text = serializers.CharField(max_length=6000)
    measurements = MeasurementSerializer(required=False, many=True, max_length=30)


class DiagnosticCreateSerializer(DiagnosticWriteSerializer):
    template = serializers.IntegerField(
        min_value=1, max_value=2**63 - 1, allow_null=True, required=False
    )
    kind = serializers.ChoiceField(
        choices=[option for option in EntryKind.choices if option[0] != EntryKind.ADDENDUM]
    )


class DiagnosticEditSerializer(DiagnosticWriteSerializer):
    base_version = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(max_length=500)


class DiagnosticAddendumSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=6000)
    reason = serializers.CharField(max_length=500)


class ApprovalWriteSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=ApprovalDecision.choices)
    quote_id = serializers.IntegerField(required=False, min_value=1)
    amount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        min_value=Decimal("0"),
        required=False,
        allow_null=True,
    )
    channel_kind = serializers.ChoiceField(choices=ApprovalChannel.choices)
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class EstimateChangeSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = EstimateChange
        fields = ("id", "previous", "amount", "author_name", "created_at")
        read_only_fields = fields


class ApprovalSerializer(serializers.ModelSerializer):
    outdated = serializers.BooleanField(read_only=True, default=False)
    quote_id = serializers.IntegerField(read_only=True, allow_null=True)
    author_name = serializers.CharField(source="author.full_name", read_only=True)

    class Meta:
        model = RepairApproval
        fields = (
            "id",
            "outdated",
            "quote_id",
            "decision",
            "amount",
            "channel_kind",
            "channel",
            "comment",
            "author_name",
            "created_at",
        )
        read_only_fields = fields


class AttachmentQuerySerializer(serializers.Serializer):
    revision = serializers.IntegerField(required=False, min_value=1)
    kind = serializers.ChoiceField(choices=AttachmentKind.choices, required=False)
    protocol = serializers.IntegerField(required=False, min_value=1)


class AttachmentWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=AttachmentKind.choices)
    revision = serializers.IntegerField(required=False, min_value=1)
    item_code = serializers.SlugField(max_length=48, required=False, allow_blank=True)
    source = serializers.ChoiceField(
        choices=CaptureSource.choices, required=False, allow_blank=True
    )
    file = serializers.FileField()


class OrderAttachmentSerializer(serializers.ModelSerializer):
    revision_id = serializers.IntegerField(read_only=True, allow_null=True)
    protocol_id = serializers.IntegerField(read_only=True, allow_null=True)
    uploaded_by_name = serializers.CharField(source="uploaded_by.full_name", read_only=True)

    class Meta:
        model = OrderAttachment
        fields = (
            "id",
            "revision_id",
            "protocol_id",
            "kind",
            "source",
            "item_code",
            "filename",
            "mime_type",
            "size",
            "sha256",
            "version",
            "uploaded_by_name",
            "created_at",
        )
        read_only_fields = fields
