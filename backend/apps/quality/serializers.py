from rest_framework import serializers

from apps.quality.models import ResultOutcome, TestProtocol, TestResult, TestTemplate


class TemplateItemSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=48)
    label = serializers.CharField(max_length=128)
    required = serializers.BooleanField(default=True)
    needs_measurement = serializers.BooleanField(required=False, default=False)
    needs_mode = serializers.BooleanField(required=False, default=False)
    needs_load = serializers.BooleanField(required=False, default=False)
    needs_duration = serializers.BooleanField(required=False, default=False)


class TemplateWriteSerializer(serializers.Serializer):
    code = serializers.SlugField(max_length=48)
    name = serializers.CharField(max_length=128)
    equipment_kind = serializers.CharField(max_length=128, allow_blank=True, required=False)
    items = TemplateItemSerializer(many=True, allow_empty=False, max_length=30)


class QualityTemplateSerializer(serializers.ModelSerializer):
    items = TemplateItemSerializer(many=True, read_only=True)

    class Meta:
        model = TestTemplate
        fields = ("id", "code", "name", "version", "equipment_kind", "items")
        read_only_fields = fields


class QualityResultSerializer(serializers.ModelSerializer):
    measured = serializers.DecimalField(
        max_digits=18, decimal_places=6, coerce_to_string=True, required=False, allow_null=True
    )
    status = serializers.ChoiceField(choices=ResultOutcome.choices)
    duration_seconds = serializers.IntegerField(
        min_value=0, max_value=3_153_600, required=False, allow_null=True
    )

    class Meta:
        model = TestResult
        fields = (
            "item_code",
            "status",
            "mode",
            "duration_seconds",
            "load",
            "measured",
            "unit",
            "note",
            "exception_reason",
        )


class ProtocolWriteSerializer(serializers.Serializer):
    template = serializers.PrimaryKeyRelatedField(queryset=TestTemplate.objects.all())
    results = QualityResultSerializer(many=True, allow_empty=False, max_length=30)


class TemplateSnapshotSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    version = serializers.IntegerField()
    equipment_kind = serializers.CharField(required=False, allow_blank=True)
    items = TemplateItemSerializer(many=True)


class QualityProtocolSerializer(serializers.ModelSerializer):
    template_snapshot = TemplateSnapshotSerializer(read_only=True)
    author_name = serializers.CharField(source="author.full_name", read_only=True)
    results = QualityResultSerializer(many=True, read_only=True)

    class Meta:
        model = TestProtocol
        fields = (
            "id",
            "template_snapshot",
            "equipment_label",
            "outcome",
            "author_name",
            "created_at",
            "results",
        )
        read_only_fields = fields
