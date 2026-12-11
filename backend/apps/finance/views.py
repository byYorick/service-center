from __future__ import annotations

from datetime import datetime, time
from uuid import uuid4

import django_filters
from django.db.models import QuerySet
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from apps.common.dates import parse_query_boundary
from apps.finance.models import CashTransaction
from apps.finance.permissions import CanManualCash, CanReverseCash, CanViewCash
from apps.finance.serializers import (
    CashManualSerializer,
    CashReverseSerializer,
    CashShiftReportSerializer,
    CashTransactionSerializer,
    _money,
)
from apps.finance.services import cash as cash_service


class CashTransactionFilter(django_filters.FilterSet):
    id = django_filters.NumberFilter()
    kind = django_filters.CharFilter()
    method = django_filters.CharFilter()
    direction = django_filters.CharFilter()
    date_from = django_filters.CharFilter(method="filter_date_from")
    date_to = django_filters.CharFilter(method="filter_date_to")
    document_ref = django_filters.CharFilter(lookup_expr="icontains")

    class Meta:
        model = CashTransaction
        fields = ("id", "kind", "method", "direction", "date_from", "date_to", "document_ref")

    def filter_date_from(
        self,
        queryset: QuerySet[CashTransaction],
        name: str,  # noqa: ARG002
        value: str,
    ) -> QuerySet[CashTransaction]:
        boundary = parse_query_boundary(value, field="date_from")
        if boundary is None:
            return queryset
        return queryset.filter(created_at__gte=boundary)

    def filter_date_to(
        self,
        queryset: QuerySet[CashTransaction],
        name: str,  # noqa: ARG002
        value: str,
    ) -> QuerySet[CashTransaction]:
        boundary = parse_query_boundary(value, field="date_to", end_of_day=True)
        if boundary is None:
            return queryset
        return queryset.filter(created_at__lte=boundary)


def period_from_query(request: Request) -> cash_service.CashPeriod:
    """Период отчёта: date_from/date_to или текущий календарный день."""
    raw_from = request.query_params.get("date_from")
    raw_to = request.query_params.get("date_to")
    today = timezone.localdate()
    tz = timezone.get_current_timezone()

    start = parse_query_boundary(raw_from, field="date_from")
    end = parse_query_boundary(raw_to, field="date_to", end_of_day=True)
    if start is None and end is None:
        start = timezone.make_aware(datetime.combine(today, time.min), tz)
        end = timezone.make_aware(datetime.combine(today, time.max), tz)
    elif start is None:
        start = timezone.make_aware(datetime.combine(today, time.min), tz)
    elif end is None:
        end = timezone.make_aware(datetime.combine(today, time.max), tz)
    return cash_service.CashPeriod(start=start, end=end)


def _shift_report_payload(report: cash_service.CashShiftReport) -> dict:
    return {
        "revenue": _money(report.revenue),
        "revenue_by_kind": {k: _money(v) for k, v in report.revenue_by_kind.items()},
        "revenue_by_method": {k: _money(v) for k, v in report.revenue_by_method.items()},
        "deposits_on_hand": _money(report.deposits_on_hand),
        "expenses": _money(report.expenses),
        "other_in": _money(report.other_in),
        "balance": _money(report.balance),
    }


@extend_schema_view(
    list=extend_schema(responses={200: CashTransactionSerializer}, tags=["cash"]),
    retrieve=extend_schema(responses={200: CashTransactionSerializer}, tags=["cash"]),
)
class CashTransactionViewSet(viewsets.ReadOnlyModelViewSet):
    """Журнал кассовых операций. PATCH/DELETE нет (BR-33)."""

    serializer_class = CashTransactionSerializer
    filterset_class = CashTransactionFilter
    search_fields = ("document_ref", "comment")
    ordering_fields = ("created_at", "id")
    ordering = ("-created_at", "-id")

    def get_permissions(self):
        if self.action == "manual":
            return [CanManualCash()]
        if self.action == "reverse":
            return [CanReverseCash()]
        return [CanViewCash()]

    def get_queryset(self):
        return CashTransaction.objects.select_related("user", "payment")

    @extend_schema(
        request=CashManualSerializer,
        responses={201: CashTransactionSerializer},
        tags=["cash"],
    )
    @action(detail=False, methods=["post"], url_path="manual")
    def manual(self, request: Request) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        serializer = CashManualSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        document_ref = (data.get("document_ref") or "").strip() or f"manual:{uuid4()}"
        txn = cash_service.register(
            direction=data["direction"],
            kind=data["kind"],
            amount=data["amount"],
            method=data["method"],
            document_ref=document_ref,
            user=request.user,
            comment=data["comment"],
        )
        txn = CashTransaction.objects.select_related("user", "payment").get(pk=txn.pk)
        return Response(
            CashTransactionSerializer(txn).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=CashReverseSerializer,
        responses={201: CashTransactionSerializer},
        tags=["cash"],
    )
    @action(detail=True, methods=["post"], url_path="reverse")
    def reverse(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        original = self.get_object()
        serializer = CashReverseSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        txn = cash_service.reverse_manual(
            transaction=original,
            user=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        txn = CashTransaction.objects.select_related("user", "payment").get(pk=txn.pk)
        return Response(
            CashTransactionSerializer(txn).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="date_from",
            type=str,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Начало периода (дата или datetime). По умолчанию — сегодня.",
        ),
        OpenApiParameter(
            name="date_to",
            type=str,
            location=OpenApiParameter.QUERY,
            required=False,
            description="Конец периода (дата или datetime). По умолчанию — сегодня.",
        ),
    ],
    responses={200: CashShiftReportSerializer},
    tags=["reports"],
)
@api_view(["GET"])
@permission_classes([CanViewCash])
def cash_shift_report(request: Request) -> Response:
    period = period_from_query(request)
    report = cash_service.shift_report(period=period)
    return Response(_shift_report_payload(report))
