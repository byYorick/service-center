from rest_framework import serializers

from apps.knowledge.models import CaseFileKind, RepairCase, RepairCaseFile, RepairCaseRevision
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
    symptom = serializers.CharField(source="published_revision.symptom", read_only=True)
    cause = serializers.CharField(source="published_revision.cause", read_only=True)
    action = serializers.CharField(source="published_revision.action", read_only=True)
    outcome = serializers.CharField(source="published_revision.outcome", read_only=True)
    source = serializers.CharField(source="published_revision.source", read_only=True)
    published_at = serializers.DateTimeField(
        source="published_revision.published_at", read_only=True
    )
    version = serializers.IntegerField(source="published_revision.version", read_only=True)
    state = serializers.CharField(source="published_revision.state", read_only=True)
    tags = serializers.ListField(
        child=serializers.CharField(), source="published_revision.tags", read_only=True
    )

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
            "source",
            "published_at",
            "version",
            "state",
            "tags",
        )
        read_only_fields = fields


class CaseDraftSerializer(serializers.Serializer):
    symptom = serializers.CharField(max_length=500)
    cause = serializers.CharField(max_length=1000)
    action = serializers.CharField(max_length=1500)
    outcome = serializers.CharField(max_length=500)
    tags = serializers.ListField(
        child=serializers.CharField(max_length=48), max_length=12, default=list
    )
    source = serializers.CharField(max_length=255)


class CaseRevisionActionSerializer(serializers.Serializer):
    operation = serializers.ChoiceField(choices=("review", "publish", "retire"))
    confirmed_anonymized = serializers.BooleanField(default=False)


class CaseFileWriteSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=180)
    kind = serializers.ChoiceField(choices=CaseFileKind.choices)
    source = serializers.CharField(max_length=255)
    compatibility = serializers.CharField(max_length=255)
    rights_confirmed = serializers.BooleanField()
    expected_sha256 = serializers.RegexField(r"^[0-9a-f]{64}$", required=False, default="")


class CaseFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = RepairCaseFile
        fields = (
            "id",
            "kind",
            "filename",
            "size",
            "sha256",
            "source",
            "compatibility",
            "created_at",
        )
        read_only_fields = fields


class CaseRevisionSerializer(serializers.ModelSerializer):
    files = CaseFileSerializer(many=True, read_only=True)
    tags = serializers.ListField(child=serializers.CharField(), read_only=True)

    class Meta:
        model = RepairCaseRevision
        fields = (
            "id",
            "version",
            "state",
            "symptom",
            "cause",
            "action",
            "outcome",
            "tags",
            "source",
            "author",
            "reviewer",
            "created_at",
            "published_at",
            "retired_by",
            "retired_at",
            "files",
        )
        read_only_fields = fields
