from decimal import Decimal

from rest_framework import serializers

from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode


class EquipmentModelSerializer(serializers.ModelSerializer):
    rated_power_w = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )
    battery_voltage_v = serializers.DecimalField(
        max_digits=8,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = EquipmentModel
        fields = ("id", "manufacturer", "name", "kind", "rated_power_w", "battery_voltage_v")
        validators = []


class EquipmentRevisionSerializer(serializers.ModelSerializer):
    equipment_model_name = serializers.CharField(source="equipment_model.name", read_only=True)

    class Meta:
        model = EquipmentRevision
        fields = (
            "id",
            "equipment_model",
            "equipment_model_name",
            "code",
            "hardware_revision",
            "firmware_revision",
            "source",
        )
        validators = []


class BoardRevisionSerializer(serializers.ModelSerializer):
    equipment_model_name = serializers.CharField(
        source="equipment_revision.equipment_model.name", read_only=True
    )
    equipment_revision_code = serializers.CharField(
        source="equipment_revision.code", read_only=True
    )

    class Meta:
        model = BoardRevision
        fields = (
            "id",
            "equipment_revision",
            "equipment_revision_code",
            "equipment_model_name",
            "pcb_code",
            "version",
            "functional_block",
            "source",
        )
        validators = []


class FaultCodeSerializer(serializers.ModelSerializer):
    equipment_model_name = serializers.CharField(source="equipment_model.name", read_only=True)
    equipment_revision_code = serializers.CharField(
        source="equipment_revision.code", read_only=True, allow_null=True
    )

    class Meta:
        model = FaultCode
        fields = (
            "id",
            "equipment_model",
            "equipment_model_name",
            "equipment_revision",
            "equipment_revision_code",
            "code",
            "description",
            "source",
            "source_date",
        )
        validators = []
