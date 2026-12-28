from __future__ import annotations

from rest_framework import serializers

from apps.clients.models import Client, ClientKind, Device, Warehouse
from apps.equipment.models import EquipmentModel, EquipmentRevision


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = (
            "id",
            "kind",
            "name",
            "phone",
            "social",
            "email",
            "inn",
            "legal_address",
            "note",
            "skip_approval",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class ClientWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=ClientKind.choices)
    name = serializers.CharField(max_length=255)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True, default="")
    social = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    inn = serializers.CharField(max_length=12, required=False, allow_blank=True, default="")
    legal_address = serializers.CharField(required=False, allow_blank=True, default="")
    note = serializers.CharField(required=False, allow_blank=True, default="")
    skip_approval = serializers.BooleanField(required=False, default=False)
    is_active = serializers.BooleanField(required=False, default=True)


class ClientUpdateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=ClientKind.choices, required=False)
    name = serializers.CharField(max_length=255, required=False)
    phone = serializers.CharField(max_length=32, required=False, allow_blank=True)
    social = serializers.CharField(max_length=255, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)
    inn = serializers.CharField(max_length=12, required=False, allow_blank=True)
    legal_address = serializers.CharField(required=False, allow_blank=True)
    note = serializers.CharField(required=False, allow_blank=True)
    skip_approval = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)


class ClientBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = ("id", "name")
        read_only_fields = fields


class WarehouseSerializer(serializers.ModelSerializer):
    client_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = Warehouse
        fields = (
            "id",
            "kind",
            "client_id",
            "name",
            "code",
            "address",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "kind", "client_id", "created_at", "updated_at")


class ClientWarehouseWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    code = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    address = serializers.CharField(max_length=512, required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(required=False, default=True)


class ClientWarehouseUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    code = serializers.CharField(max_length=64, required=False, allow_blank=True)
    address = serializers.CharField(max_length=512, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class ServiceWarehouseUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    address = serializers.CharField(max_length=512, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class DeviceSerializer(serializers.ModelSerializer):
    client_id = serializers.IntegerField(read_only=True)
    site_id = serializers.IntegerField(read_only=True, allow_null=True)
    client = ClientBriefSerializer(read_only=True)
    equipment_model_name = serializers.CharField(
        source="equipment_model.name", allow_null=True, read_only=True
    )
    equipment_revision_code = serializers.CharField(
        source="equipment_revision.code", allow_null=True, read_only=True
    )

    class Meta:
        model = Device
        fields = (
            "id",
            "client_id",
            "client",
            "site_id",
            "equipment_model",
            "equipment_model_name",
            "equipment_revision",
            "equipment_revision_code",
            "kind",
            "brand",
            "model",
            "serial_number",
            "note",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class DeviceIdentificationSerializer(serializers.Serializer):
    equipment_model = serializers.PrimaryKeyRelatedField(
        queryset=EquipmentModel.objects.all(), required=False, allow_null=True
    )
    equipment_revision = serializers.PrimaryKeyRelatedField(
        queryset=EquipmentRevision.objects.all(), required=False, allow_null=True
    )


class DeviceWriteSerializer(DeviceIdentificationSerializer):
    kind = serializers.CharField(max_length=128)
    brand = serializers.CharField(max_length=128, required=False, allow_blank=True, default="")
    model = serializers.CharField(max_length=128, required=False, allow_blank=True, default="")
    serial_number = serializers.CharField(
        max_length=128,
        required=False,
        allow_blank=True,
        default="",
    )
    site_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    note = serializers.CharField(required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(required=False, default=True)


class DeviceUpdateSerializer(DeviceIdentificationSerializer):
    kind = serializers.CharField(max_length=128, required=False)
    brand = serializers.CharField(max_length=128, required=False, allow_blank=True)
    model = serializers.CharField(max_length=128, required=False, allow_blank=True)
    serial_number = serializers.CharField(max_length=128, required=False, allow_blank=True)
    site_id = serializers.IntegerField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
