from rest_framework import serializers

from apps.diagnostics.models import Measurement
from apps.equipment.models import BoardComponent, BoardImage
from apps.warehouse.models import Part


class BoardPhotoWriteSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=180)
    source = serializers.CharField(max_length=255)
    confirmed = serializers.BooleanField()


class BoardPhotoSerializer(serializers.ModelSerializer):
    class Meta:
        model = BoardImage
        fields = (
            "id",
            "board",
            "version",
            "filename",
            "width",
            "height",
            "sha256",
            "source",
            "created_at",
        )
        read_only_fields = fields


class BoardMarkerWriteSerializer(serializers.Serializer):
    position = serializers.RegexField(r"^[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё0-9._-]{0,31}$")
    x = serializers.DecimalField(max_digits=7, decimal_places=6, min_value=0, max_value=1)
    y = serializers.DecimalField(max_digits=7, decimal_places=6, min_value=0, max_value=1)
    part = serializers.PrimaryKeyRelatedField(
        queryset=Part.objects.filter(is_active=True),
        allow_null=True,
        default=None,
    )
    measurement = serializers.PrimaryKeyRelatedField(
        queryset=Measurement.objects.select_related("revision__entry"),
        allow_null=True,
        default=None,
    )


class BoardMarkerSerializer(serializers.ModelSerializer):
    part_article = serializers.CharField(source="part.article", allow_null=True, read_only=True)
    order = serializers.SerializerMethodField()
    measurement = serializers.SerializerMethodField()

    class Meta:
        model = BoardComponent
        fields = ("id", "position", "x", "y", "part", "part_article", "measurement", "order")
        read_only_fields = fields

    def get_order(self, row) -> int | None:
        if row.measurement_id is not None:
            pk = row.measurement.revision.entry.order_id
            if pk in self.context.get("visible_orders", ()):
                return pk
        return None

    def get_measurement(self, row) -> int | None:
        return row.measurement_id if self.get_order(row) is not None else None
