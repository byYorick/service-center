from rest_framework import serializers

from apps.knowledge.models import RepairCase
from apps.warehouse.models import Part


class RepairCaseWriteSerializer(serializers.Serializer):
    symptom = serializers.CharField(max_length=500)
    cause = serializers.CharField(max_length=1000)
    action = serializers.CharField(max_length=1500)
    outcome = serializers.CharField(max_length=500)
    part = serializers.PrimaryKeyRelatedField(
        queryset=Part.objects.all(), required=False, allow_null=True
    )
    confirmed_anonymized = serializers.BooleanField()


class RepairCaseSerializer(serializers.ModelSerializer):
    equipment_model_name = serializers.CharField(
        source="equipment_model.name", read_only=True, allow_null=True
    )
    equipment_revision_code = serializers.CharField(
        source="equipment_revision.code", read_only=True, allow_null=True
    )
    fault_code_label = serializers.CharField(
        source="fault_code.code", read_only=True, allow_null=True
    )
    part_article = serializers.CharField(source="part.article", read_only=True, allow_null=True)

    class Meta:
        model = RepairCase
        fields = (
            "id",
            "equipment_model",
            "equipment_model_name",
            "equipment_revision",
            "equipment_revision_code",
            "fault_code",
            "fault_code_label",
            "part",
            "part_article",
            "symptom",
            "cause",
            "action",
            "outcome",
            "published_at",
        )
        read_only_fields = fields
