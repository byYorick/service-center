from decimal import Decimal

from rest_framework import serializers

from apps.trade.models import OfferCurrency
from apps.warehouse.models import LotCondition

ZERO = Decimal("0")


class TextIdentifier(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


def quantity(*, default=serializers.empty):
    return serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        min_value=Decimal("0.001"),
        default=default,
    )


def money(*, default=serializers.empty, optional=False):
    return serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        min_value=ZERO,
        default=default,
        allow_null=optional,
    )


class PositionSerializer(serializers.Serializer):
    sku = TextIdentifier(max_length=64)
    quantity = quantity()
    condition = serializers.ChoiceField(choices=LotCondition.choices, default=LotCondition.NEW)
    unit = serializers.CharField(max_length=16, required=False)


class OpeningImportSerializer(PositionSerializer):
    warehouse = TextIdentifier(max_length=32)
    location = TextIdentifier(max_length=40, required=False)
    owner = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    unit_cost = money(default=ZERO)
    comment = serializers.CharField(max_length=500, default="")
    client_unit_price = money(default=ZERO)


class PurchaseImportSerializer(PositionSerializer):
    supplier = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    document_number = TextIdentifier(max_length=64)
    date = serializers.DateField()
    unit_cost = money()
    sale_price = money(default=None, optional=True)


class OfferImportSerializer(serializers.Serializer):
    sku = TextIdentifier(max_length=64)
    supplier = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    vendor_sku = TextIdentifier(max_length=128)
    url = serializers.URLField(max_length=500, default="")
    unit_price = money()
    delivery_cost = money(default=None, optional=True)
    currency = serializers.ChoiceField(choices=OfferCurrency.choices)
    pack_size = quantity(default=Decimal("1"))
    minimum_quantity = quantity(default=Decimal("1"))
    order_multiple = quantity(default=Decimal("1"))
    available_quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        min_value=ZERO,
        default=None,
        allow_null=True,
    )
    lead_days = serializers.IntegerField(
        min_value=0, max_value=32767, default=None, allow_null=True
    )
    observed_at = serializers.DateTimeField()
    valid_until = serializers.DateField()
    source = serializers.CharField(max_length=255)


class AlternativeImportSerializer(serializers.Serializer):
    sku = TextIdentifier(max_length=64)
    replacement_sku = TextIdentifier(max_length=64)
    board = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    source = serializers.CharField(max_length=255)
    conditions = serializers.CharField(max_length=1000, default="")


FORMATS = {
    "opening": OpeningImportSerializer,
    "purchase": PurchaseImportSerializer,
    "offer": OfferImportSerializer,
    "alternative": AlternativeImportSerializer,
}
