from rest_framework import serializers

from apps.orders.models import RepairPartRequirement
from apps.orders.serializers import OrderPartSerializer
from apps.warehouse.models import LotCondition, StockReservation


class StockReservationSerializer(serializers.ModelSerializer):
    lot_barcode = serializers.CharField(source="lot.barcode", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    warehouse_name = serializers.CharField(source="location.warehouse.name", read_only=True)
    repair_code = serializers.CharField(
        source="repair_location.code",
        read_only=True,
        allow_null=True,
        default=None,
    )

    class Meta:
        model = StockReservation
        fields = (
            "id",
            "lot",
            "lot_barcode",
            "location",
            "location_code",
            "warehouse_name",
            "owner",
            "repair_location",
            "repair_code",
            "quantity",
            "reserved",
            "issued",
            "used",
            "returned",
            "scrapped",
            "released",
            "created_by",
            "created_at",
        )
        read_only_fields = fields


class LinkedRequestSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.CharField()
    draft = serializers.BooleanField()


class RequirementSerializer(serializers.ModelSerializer):
    part_name = serializers.CharField(source="part.name", read_only=True)
    part_article = serializers.CharField(source="part.article", read_only=True)
    reservations = StockReservationSerializer(
        source="stock_reservations", many=True, read_only=True
    )
    requests = LinkedRequestSerializer(many=True, read_only=True)
    free_stock = serializers.DecimalField(max_digits=18, decimal_places=3, read_only=True)
    expected = serializers.DecimalField(max_digits=18, decimal_places=3, read_only=True)
    shortage = serializers.DecimalField(max_digits=18, decimal_places=3, read_only=True)
    outstanding = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        coerce_to_string=True,
        read_only=True,
    )

    class Meta:
        model = RepairPartRequirement
        fields = (
            "id",
            "part",
            "part_name",
            "part_article",
            "quantity",
            "comment",
            "reservations",
            "outstanding",
            "requests",
            "free_stock",
            "expected",
            "shortage",
            "created_by",
            "created_at",
            "cancelled_at",
            "cancelled_by",
        )
        read_only_fields = fields


class RequirementWriteSerializer(serializers.Serializer):
    part = serializers.IntegerField(min_value=1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    comment = serializers.CharField(max_length=1000, allow_blank=True, required=False)


class ReserveForRequirementSerializer(serializers.Serializer):
    lot = serializers.IntegerField(required=False, min_value=1)
    warehouse = serializers.IntegerField(required=False, min_value=1)
    location = serializers.IntegerField(required=False, min_value=1)
    condition = serializers.ChoiceField(choices=LotCondition.choices, required=False)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)


class QuickConsumeSerializer(ReserveForRequirementSerializer):
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        coerce_to_string=True,
    )


class ReservationActionSerializer(serializers.Serializer):
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    reason = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        coerce_to_string=True,
    )


class ReservationActionResultSerializer(serializers.Serializer):
    reservation = StockReservationSerializer()
    part = OrderPartSerializer(required=False)
