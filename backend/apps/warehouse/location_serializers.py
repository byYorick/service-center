from rest_framework import serializers

from apps.warehouse.models import StorageLocation, StorageLocationKind

LOCATION_CODE = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$"


class StorageLocationSerializer(serializers.ModelSerializer):
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    parent_code = serializers.CharField(
        source="parent.code",
        read_only=True,
        default=None,
        allow_null=True,
    )

    class Meta:
        model = StorageLocation
        fields = (
            "id",
            "warehouse",
            "warehouse_name",
            "parent",
            "parent_code",
            "kind",
            "code",
            "name",
            "barcode",
        )
        read_only_fields = fields


class StorageLocationWriteSerializer(serializers.Serializer):
    warehouse = serializers.IntegerField(min_value=1)
    parent = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    kind = serializers.ChoiceField(
        choices=[
            (kind.value, kind.label)
            for kind in StorageLocationKind
            if kind
            not in (
                StorageLocationKind.UNPLACED,
                StorageLocationKind.QUARANTINE,
                StorageLocationKind.REPAIR,
            )
        ],
    )
    code = serializers.RegexField(LOCATION_CODE, max_length=40)
    name = serializers.CharField(max_length=120)


class StorageLocationRenameSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)


class LocationContentsSerializer(serializers.Serializer):
    lot_id = serializers.IntegerField()
    barcode = serializers.CharField(source="lot__barcode")
    article = serializers.CharField(source="lot__part__article")
    name = serializers.CharField(source="lot__part__name")
    owner_id = serializers.IntegerField(allow_null=True)
    owner_name = serializers.CharField(source="owner__name", allow_null=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class LotLocationSerializer(serializers.Serializer):
    location_id = serializers.IntegerField()
    location_code = serializers.CharField(source="location__code")
    location_kind = serializers.ChoiceField(
        source="location__kind", choices=StorageLocationKind.choices
    )
    warehouse_id = serializers.IntegerField()
    warehouse_name = serializers.CharField(source="warehouse__name")
    owner_id = serializers.IntegerField(allow_null=True)
    owner_name = serializers.CharField(source="owner__name", allow_null=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    available_quantity = serializers.DecimalField(max_digits=12, decimal_places=3)


class QuarantineReleaseSerializer(serializers.Serializer):
    lot = serializers.IntegerField(min_value=1)
    from_location = serializers.IntegerField(min_value=1)
    to_location = serializers.IntegerField(min_value=1)
    owner = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    comment = serializers.CharField(max_length=1000)
