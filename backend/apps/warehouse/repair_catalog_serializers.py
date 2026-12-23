from decimal import Decimal

from rest_framework import serializers

from apps.equipment.models import BoardRevision
from apps.warehouse.models import Part, PartAlternative, RepairKit
from apps.warehouse.repair_catalog_models import AlternativeStatus


class AlternativeReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=AlternativeStatus.choices)
    source = serializers.CharField(max_length=255)
    conditions = serializers.CharField(max_length=1000, allow_blank=True, default="")


class AlternativeWriteSerializer(AlternativeReviewSerializer):
    part = serializers.PrimaryKeyRelatedField(queryset=Part.objects.filter(is_active=True))
    replacement = serializers.PrimaryKeyRelatedField(queryset=Part.objects.filter(is_active=True))
    board = serializers.PrimaryKeyRelatedField(
        queryset=BoardRevision.objects.all(), allow_null=True, default=None
    )
    status = serializers.ChoiceField(
        choices=AlternativeStatus.choices, default=AlternativeStatus.CANDIDATE
    )


class AlternativeSerializer(serializers.ModelSerializer):
    board_version = serializers.CharField(source="board.version", allow_null=True, read_only=True)
    replacement_article = serializers.CharField(source="replacement.article", read_only=True)
    replacement_name = serializers.CharField(source="replacement.name", read_only=True)
    board_code = serializers.CharField(source="board.pcb_code", allow_null=True, read_only=True)

    class Meta:
        model = PartAlternative
        fields = (
            "id",
            "part",
            "replacement",
            "replacement_article",
            "replacement_name",
            "board",
            "board_code",
            "board_version",
            "status",
            "source",
            "conditions",
            "author",
            "updated_at",
        )


class KitItemWriteSerializer(serializers.Serializer):
    part = serializers.PrimaryKeyRelatedField(queryset=Part.objects.filter(is_active=True))
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))


class KitWriteSerializer(serializers.Serializer):
    base_version = serializers.IntegerField(min_value=0, required=False)
    code = serializers.SlugField(max_length=48)
    name = serializers.CharField(max_length=128)
    board = serializers.PrimaryKeyRelatedField(
        queryset=BoardRevision.objects.all(), allow_null=True, default=None
    )
    items = KitItemWriteSerializer(many=True, min_length=1, max_length=50)


class KitItemSerializer(serializers.Serializer):
    part_name = serializers.CharField(source="part.name")
    unit = serializers.CharField(source="part.unit")
    part = serializers.IntegerField(source="part_id")
    part_article = serializers.CharField(source="part.article")
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3)


class KitSerializer(serializers.ModelSerializer):
    board_code = serializers.CharField(source="board.pcb_code", allow_null=True, read_only=True)
    board_version = serializers.CharField(source="board.version", allow_null=True, read_only=True)
    items = KitItemSerializer(many=True, read_only=True)

    class Meta:
        model = RepairKit
        fields = (
            "id",
            "code",
            "version",
            "name",
            "board",
            "board_code",
            "board_version",
            "created_at",
            "items",
        )


class KitAvailabilitySerializer(serializers.Serializer):
    part = serializers.IntegerField()
    part_article = serializers.CharField()
    required = serializers.DecimalField(max_digits=12, decimal_places=3)
    available = serializers.DecimalField(max_digits=16, decimal_places=3)


class KitApplySerializer(serializers.Serializer):
    kit = serializers.PrimaryKeyRelatedField(queryset=RepairKit.objects.all())
