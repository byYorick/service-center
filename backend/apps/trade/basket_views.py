from decimal import Decimal

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.trade.basket_selectors import compare_baskets
from apps.trade.permissions import CanViewProcurement


class BasketRequestItemSerializer(serializers.Serializer):
    part = serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))


class BasketRequestSerializer(serializers.Serializer):
    items = BasketRequestItemSerializer(many=True, min_length=1, max_length=50)

    def validate_items(self, items):
        if len({item["part"] for item in items}) != len(items):
            raise serializers.ValidationError("Запчасть можно указать в корзине только один раз.")
        return items


class BasketQuoteLineSerializer(serializers.Serializer):
    part = serializers.IntegerField()
    part_article = serializers.CharField()
    part_name = serializers.CharField()
    required = serializers.DecimalField(max_digits=12, decimal_places=3)
    unit = serializers.CharField()
    offer = serializers.IntegerField()
    vendor_sku = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3)
    goods_total = serializers.DecimalField(max_digits=24, decimal_places=2)
    availability = serializers.ChoiceField(choices=("enough", "unknown", "shortfall"))
    fresh = serializers.BooleanField()
    lead_days = serializers.IntegerField(allow_null=True)


class BasketQuoteSerializer(serializers.Serializer):
    supplier = serializers.IntegerField()
    supplier_name = serializers.CharField()
    currency = serializers.CharField()
    lines = BasketQuoteLineSerializer(many=True)
    missing = serializers.ListField(child=serializers.IntegerField())
    goods_total = serializers.DecimalField(max_digits=26, decimal_places=2)
    delivery_cost = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True)
    total = serializers.DecimalField(max_digits=26, decimal_places=2, allow_null=True)
    lead_days = serializers.IntegerField(allow_null=True)
    at_risk = serializers.BooleanField()


class BasketCompareView(APIView):
    permission_classes = [CanViewProcurement]

    @extend_schema(request=BasketRequestSerializer, responses=BasketQuoteSerializer(many=True))
    def post(self, request):
        form = BasketRequestSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        return Response(
            BasketQuoteSerializer(compare_baskets(form.validated_data["items"]), many=True).data
        )
