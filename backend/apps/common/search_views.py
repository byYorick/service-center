from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.permissions import CanViewDevice
from apps.common.search import search_equipment, search_locations, search_orders, search_parts
from apps.orders.permissions import CanViewOrder
from apps.warehouse.permissions import CanViewPart, CanViewStockLot


class SearchQuerySerializer(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=100)


class SearchHitSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    detail = serializers.CharField(allow_blank=True)
    url = serializers.CharField()


class GlobalSearchSerializer(serializers.Serializer):
    orders = SearchHitSerializer(many=True)
    parts = SearchHitSerializer(many=True)
    locations = SearchHitSerializer(many=True)
    equipment = SearchHitSerializer(many=True)


class GlobalSearchView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[SearchQuerySerializer], responses=GlobalSearchSerializer)
    def get(self, request):
        form = SearchQuerySerializer(data=request.query_params)
        form.is_valid(raise_exception=True)
        term = form.validated_data["q"]
        result = {
            "orders": search_orders(request.user, term)
            if CanViewOrder().has_permission(request, self)
            else [],
            "parts": search_parts(term) if CanViewPart().has_permission(request, self) else [],
            "locations": search_locations(term)
            if CanViewStockLot().has_permission(request, self)
            else [],
            "equipment": search_equipment(term)
            if CanViewDevice().has_permission(request, self)
            else [],
        }
        return Response(GlobalSearchSerializer(result).data)
