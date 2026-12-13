from datetime import timedelta

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.reports.permissions import CanViewCostReport, CanViewReports
from apps.reports.selectors.common import ReportPeriod
from apps.reports.selectors.electronics import electronics_dashboard
from apps.reports.services.electronics_export import export_electronics
from apps.reports.xlsx import XlsxReportMixin, xlsx_response


class ElectronicsPeriodSerializer(serializers.Serializer):
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)
    page = serializers.IntegerField(min_value=1, max_value=100_000, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=100, default=100)
    format = serializers.ChoiceField(choices=("json", "xlsx"), default="json")

    def validate(self, data):
        end = data.get("date_to", timezone.localdate())
        start = data.get("date_from", end - timedelta(days=29))
        if end < start or (end - start).days > 365:
            raise serializers.ValidationError("Выберите период до 366 календарных дней.")
        return {**data, "date_from": start, "date_to": end}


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


class ElectronicsStageSerializer(serializers.Serializer):
    status = serializers.CharField()
    interval_count = serializers.IntegerField()
    seconds = serializers.IntegerField()


class ElectronicsWorkloadSerializer(serializers.Serializer):
    technician = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    active = serializers.IntegerField()
    issued = serializers.IntegerField()


class ElectronicsDefectSerializer(serializers.Serializer):
    reason = serializers.CharField()
    unit = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3)


class ElectronicsActivitySerializer(serializers.Serializer):
    irreparable = serializers.IntegerField()
    declined = serializers.IntegerField()
    repeated_90d = serializers.IntegerField()
    labor_minutes = serializers.IntegerField(allow_null=True)
    work_lines_with_duration = serializers.IntegerField()
    work_lines_without_duration = serializers.IntegerField()
    alternative_lines = serializers.IntegerField()
    alternative_orders = serializers.IntegerField()
    stages = ElectronicsStageSerializer(many=True)
    workload = ElectronicsWorkloadSerializer(many=True)
    defects = ElectronicsDefectSerializer(many=True)


class ElectronicsReportSerializer(serializers.Serializer):
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    cash_revenue = serializers.DecimalField(max_digits=18, decimal_places=2)
    cash_period_net = serializers.DecimalField(max_digits=18, decimal_places=2)
    document_revenue = serializers.DecimalField(max_digits=18, decimal_places=2)
    document_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    gross_margin = serializers.DecimalField(max_digits=18, decimal_places=2)
    repairs = ElectronicsRepairSerializer()
    activity = ElectronicsActivitySerializer()
    stock_rows = serializers.IntegerField()
    stale_parts = serializers.IntegerField()
    average_stock_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    consumed_stock_cost = serializers.DecimalField(max_digits=18, decimal_places=2)
    stock_turnover = serializers.DecimalField(max_digits=18, decimal_places=3, allow_null=True)
    stock = ElectronicsStockSerializer(many=True)


class ElectronicsReportView(XlsxReportMixin, APIView):
    permission_classes = [CanViewReports, CanViewCostReport]

    @extend_schema(
        parameters=[ElectronicsPeriodSerializer],
        responses={
            200: ElectronicsReportSerializer,
            (
                200,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ): OpenApiTypes.BINARY,
        },
    )
    def get(self, request):
        serializer = ElectronicsPeriodSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        period = ReportPeriod(date_from=data["date_from"], date_to=data["date_to"])
        if data["format"] == "xlsx":
            result = ElectronicsReportSerializer(
                electronics_dashboard(period=period, stop=None)
            ).data
            return xlsx_response(name="electronics", content=export_electronics(result))
        start = (data["page"] - 1) * data["page_size"]
        result = electronics_dashboard(period=period, start=start, stop=start + data["page_size"])
        return Response(ElectronicsReportSerializer(result).data)
