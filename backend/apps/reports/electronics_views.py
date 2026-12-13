from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.reports.permissions import CanViewCostReport, CanViewReports
from apps.reports.selectors.common import ReportPeriod
from apps.reports.selectors.electronics import electronics_dashboard


class ElectronicsPeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)

    def validate(self, data):
        end = data.get("date_to", timezone.localdate())
        start = data.get("date_from", end - timedelta(days=29))
        if end < start or (end - start).days > 365:
            raise serializers.ValidationError("Выберите период до 366 календарных дней.")
        return {"date_from": start, "date_to": end}


class ElectronicsRepairSerializer(serializers.Serializer):
    issued = serializers.IntegerField()
    warranty = serializers.IntegerField()
    average_seconds = serializers.IntegerField()
    warranty_part_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    passed = serializers.IntegerField()
    failed = serializers.IntegerField()


class ElectronicsStockSerializer(serializers.Serializer):
    article = serializers.CharField()
    name = serializers.CharField()
    unit = serializers.CharField()
    physical = serializers.DecimalField(max_digits=18, decimal_places=3)
    reserved = serializers.DecimalField(max_digits=18, decimal_places=3)
    available = serializers.DecimalField(max_digits=18, decimal_places=3)
    quarantine = serializers.DecimalField(max_digits=18, decimal_places=3)
    issued = serializers.DecimalField(max_digits=18, decimal_places=3)
    min_stock = serializers.DecimalField(max_digits=18, decimal_places=3)
    net_consumption = serializers.DecimalField(max_digits=18, decimal_places=3)
    written_off = serializers.DecimalField(max_digits=18, decimal_places=3)
    last_movement = serializers.DateTimeField(allow_null=True)


class ElectronicsReportSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    cash_revenue = serializers.DecimalField(max_digits=18, decimal_places=2)
    cash_period_net = serializers.DecimalField(max_digits=18, decimal_places=2)
    document_revenue = serializers.DecimalField(max_digits=18, decimal_places=2)
    document_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    gross_margin = serializers.DecimalField(max_digits=18, decimal_places=2)
    repairs = ElectronicsRepairSerializer()
    stock_rows = serializers.IntegerField()
    stale_parts = serializers.IntegerField()
    average_stock_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    consumed_stock_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    stock_turnover = serializers.DecimalField(max_digits=18, decimal_places=3, allow_null=True)
    stock = ElectronicsStockSerializer(many=True)


class ElectronicsReportView(APIView):
    permission_classes = [CanViewReports, CanViewCostReport]

    @extend_schema(parameters=[ElectronicsPeriodSerializer], responses=ElectronicsReportSerializer)
    def get(self, request):
        serializer = ElectronicsPeriodSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        result = electronics_dashboard(period=ReportPeriod(**serializer.validated_data))
        return Response(ElectronicsReportSerializer(result).data)
