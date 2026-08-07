from __future__ import annotations

from decimal import Decimal
from typing import Any

import django_filters
from django.db.models import DateField, Exists, OuterRef, Prefetch, QuerySet, Subquery, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Warehouse
from apps.common.pagination import StandardPagination
from apps.finance.models import ZERO_MONEY
from apps.loaners.models import (
    DepositAction,
    LoanerIssue,
    LoanerItem,
    LoanerRepair,
    LoanerRepairPart,
    LoanerRepairWork,
    LoanerResolution,
)
from apps.loaners.permissions import (
    CanChangeLoanerItem,
    CanIssueLoaner,
    CanManageLoanerFund,
    CanManageLoanerRepair,
    CanViewLoanerFund,
    CanViewLoanerRepair,
)
from apps.loaners.serializers import (
    LoanerExchangeSerializer,
    LoanerIssueSerializer,
    LoanerItemCreateSerializer,
    LoanerItemDetailSerializer,
    LoanerItemListSerializer,
    LoanerLostSerializer,
    LoanerOnHandRowSerializer,
    LoanerRepairCreateSerializer,
    LoanerRepairDetailSerializer,
    LoanerRepairListSerializer,
    LoanerRepairNoteSerializer,
    LoanerRepairPartSerializer,
    LoanerRepairPartWriteSerializer,
    LoanerRepairWorkSerializer,
    LoanerRepairWorkWriteSerializer,
    LoanerReturnSerializer,
    WriteOffSerializer,
    order_money_block,
    serialize_loaner_issue,
    serialize_loaner_item,
    serialize_loaner_repair,
)
from apps.loaners.services import fund as fund_service
from apps.loaners.services import issues as issues_service
from apps.loaners.services import repairs as repairs_service
from apps.orders.models import RepairOrder, WorkType
from apps.warehouse.models import LotSource, Part, StockLot


class LoanerItemFilter(django_filters.FilterSet):
    state = django_filters.CharFilter()
    part = django_filters.NumberFilter(field_name="part_id")
    overdue = django_filters.BooleanFilter(method="filter_overdue")

    class Meta:
        model = LoanerItem
        fields = ("state", "part", "overdue")

    def filter_overdue(
        self,
        queryset: QuerySet[LoanerItem],
        name: str,  # noqa: ARG002
        value: bool,
    ) -> QuerySet[LoanerItem]:
        today = timezone.localdate()
        pending_overdue = LoanerIssue.objects.filter(
            item_id=OuterRef("pk"),
            resolution=LoanerResolution.PENDING,
            due_date__lt=today,
        )
        if value:
            return queryset.filter(Exists(pending_overdue))
        return queryset.exclude(Exists(pending_overdue))


class LoanerOnHandPagination(StandardPagination):
    """Пагинация отчёта с суммой залогов по всей выборке (до page slice)."""

    def get_paginated_response(self, data: list[Any]) -> Response:
        deposits_total = getattr(self, "deposits_total", "0.00")
        return Response(
            {
                "count": self.page.paginator.count,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "deposits_total": deposits_total,
                "results": data,
            }
        )


def _pending_prefetch() -> Prefetch:
    return Prefetch(
        "issues",
        queryset=LoanerIssue.objects.select_related("order__client").order_by(
            "-issued_at",
            "-id",
        ),
    )


def _items_queryset() -> QuerySet[LoanerItem]:
    return LoanerItem.objects.select_related("part", "origin_order").prefetch_related(
        _pending_prefetch(),
    )


def _annotate_due(qs: QuerySet[LoanerItem]) -> QuerySet[LoanerItem]:
    pending_due = (
        LoanerIssue.objects.filter(
            item_id=OuterRef("pk"),
            resolution=LoanerResolution.PENDING,
        )
        .order_by("-issued_at", "-id")
        .values("due_date")[:1]
    )
    return qs.annotate(due=Subquery(pending_due, output_field=DateField()))


@extend_schema_view(
    list=extend_schema(responses={200: LoanerItemListSerializer}, tags=["loaner-items"]),
    retrieve=extend_schema(
        responses={200: LoanerItemDetailSerializer},
        tags=["loaner-items"],
    ),
    create=extend_schema(
        request=LoanerItemCreateSerializer,
        responses={201: LoanerItemListSerializer},
        tags=["loaner-items"],
    ),
)
class LoanerItemViewSet(viewsets.ModelViewSet):
    """Подменный фонд: список, карточка, постановка, ремонт, списание."""

    http_method_names = ["get", "post", "head", "options"]
    filterset_class = LoanerItemFilter
    search_fields = (
        "inventory_no",
        "serial_number",
        "barcode",
        "part__article",
        "part__name",
    )
    ordering_fields = ("inventory_no", "state", "due")
    ordering = ("inventory_no",)

    def get_permissions(self):
        if self.action == "create":
            return [CanManageLoanerFund()]
        if self.action == "write_off":
            return [CanChangeLoanerItem()]
        return [CanViewLoanerFund()]

    def get_queryset(self) -> QuerySet[LoanerItem]:
        return _annotate_due(_items_queryset())

    def get_serializer_class(self):
        if self.action == "retrieve":
            return LoanerItemDetailSerializer
        return LoanerItemListSerializer

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = LoanerItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        part = get_object_or_404(Part, pk=data["part_id"])
        origin_order = None
        if data.get("origin_order_id") is not None:
            origin_order = get_object_or_404(RepairOrder, pk=data["origin_order_id"])
        source_lot = None
        if data.get("source_lot_id") is not None:
            source_lot = get_object_or_404(StockLot, pk=data["source_lot_id"])
        source_warehouse = None
        if data.get("source_warehouse_id") is not None:
            source_warehouse = get_object_or_404(Warehouse, pk=data["source_warehouse_id"])
        item = fund_service.create_item(
            part=part,
            inventory_no=data["inventory_no"],
            exchange_price=data["exchange_price"],
            acquired_cost=data["acquired_cost"],
            origin=data["origin"],
            user=request.user,
            serial_number=data.get("serial_number", ""),
            condition=data.get("condition", "used"),
            origin_order=origin_order,
            source_lot=source_lot,
            source_warehouse=source_warehouse,
        )
        return Response(
            serialize_loaner_item(item, request=request),
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=WriteOffSerializer,
        responses={200: LoanerItemListSerializer},
        tags=["loaner-items"],
    )
    @action(detail=True, methods=["post"], url_path="write-off")
    def write_off(self, request: Request, pk: str | None = None) -> Response:
        item = self.get_object()
        serializer = WriteOffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = fund_service.write_off(
            item=item,
            reason=serializer.validated_data["reason"],
            user=request.user,
        )
        return Response(serialize_loaner_item(updated, request=request))


class LoanerRepairFilter(django_filters.FilterSet):
    status = django_filters.CharFilter()
    item = django_filters.NumberFilter(field_name="item_id")
    item_inventory_no = django_filters.CharFilter(
        field_name="item__inventory_no",
        lookup_expr="icontains",
    )

    class Meta:
        model = LoanerRepair
        fields = ("status", "item", "item_inventory_no")


@extend_schema_view(
    list=extend_schema(responses={200: LoanerRepairListSerializer}, tags=["loaner-repairs"]),
    retrieve=extend_schema(
        responses={200: LoanerRepairDetailSerializer},
        tags=["loaner-repairs"],
    ),
    create=extend_schema(
        request=LoanerRepairCreateSerializer,
        responses={201: LoanerRepairDetailSerializer},
        tags=["loaner-repairs"],
    ),
    partial_update=extend_schema(
        request=LoanerRepairNoteSerializer,
        responses={200: LoanerRepairDetailSerializer},
        tags=["loaner-repairs"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["loaner-repairs"]),
)
class LoanerRepairViewSet(viewsets.ModelViewSet):
    """Ремонт подменной единицы: черновик, позиции, проведение (BR-27, BR-46)."""

    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = LoanerRepairFilter
    search_fields = ("item__inventory_no", "note", "item__barcode")
    ordering_fields = ("created_at", "status", "id")
    ordering = ("-created_at", "-id")

    def get_permissions(self):
        if self.action in (
            "create",
            "partial_update",
            "update",
            "destroy",
            "parts",
            "destroy_part",
            "works",
            "destroy_work",
            "post_document",
            "void",
        ):
            return [CanManageLoanerRepair()]
        return [CanViewLoanerRepair()]

    def get_queryset(self) -> QuerySet[LoanerRepair]:
        return LoanerRepair.objects.select_related(
            "item",
            "item__part",
            "created_by",
        ).prefetch_related(
            "parts__lot__part",
            "works__work_type",
        )

    def get_serializer_class(self):
        if self.action == "list":
            return LoanerRepairListSerializer
        return LoanerRepairDetailSerializer

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = LoanerRepairCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = get_object_or_404(LoanerItem, pk=serializer.validated_data["item"])
        repair = repairs_service.create_draft(
            item=item,
            user=request.user,
            note=serializer.validated_data.get("note", ""),
        )
        return Response(
            serialize_loaner_repair(repair, request=request),
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        repair = self.get_object()
        serializer = LoanerRepairNoteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = repairs_service.update_draft(
            repair=repair,
            note=serializer.validated_data.get("note", repair.note),
        )
        return Response(serialize_loaner_repair(updated, request=request))

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        repair = self.get_object()
        repairs_service.delete_draft(repair=repair)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=LoanerRepairPartWriteSerializer,
        responses={201: LoanerRepairPartSerializer},
        tags=["loaner-repairs"],
    )
    @action(detail=True, methods=["post"], url_path="parts")
    def parts(self, request: Request, pk: str | None = None) -> Response:
        repair = self.get_object()
        serializer = LoanerRepairPartWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        lot = get_object_or_404(StockLot, pk=serializer.validated_data["lot"])
        part = repairs_service.add_part(
            repair=repair,
            lot=lot,
            quantity=serializer.validated_data["quantity"],
        )
        return Response(
            LoanerRepairPartSerializer(part, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(responses={204: None}, tags=["loaner-repairs"])
    @action(detail=True, methods=["delete"], url_path=r"parts/(?P<part_id>[^/.]+)")
    def destroy_part(
        self,
        request: Request,
        pk: str | None = None,
        part_id: str | None = None,
    ) -> Response:
        repair = self.get_object()
        part = get_object_or_404(LoanerRepairPart, pk=part_id, repair=repair)
        repairs_service.remove_part(repair=repair, part=part)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=LoanerRepairWorkWriteSerializer,
        responses={201: LoanerRepairWorkSerializer},
        tags=["loaner-repairs"],
    )
    @action(detail=True, methods=["post"], url_path="works")
    def works(self, request: Request, pk: str | None = None) -> Response:
        repair = self.get_object()
        serializer = LoanerRepairWorkWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        work_type = get_object_or_404(WorkType, pk=data["work_type"])
        work = repairs_service.add_work(
            repair=repair,
            work_type=work_type,
            quantity=data.get("quantity", Decimal("1")),
            price=data.get("price"),
        )
        return Response(
            LoanerRepairWorkSerializer(work).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(responses={204: None}, tags=["loaner-repairs"])
    @action(detail=True, methods=["delete"], url_path=r"works/(?P<work_id>[^/.]+)")
    def destroy_work(
        self,
        request: Request,
        pk: str | None = None,
        work_id: str | None = None,
    ) -> Response:
        repair = self.get_object()
        work = get_object_or_404(LoanerRepairWork, pk=work_id, repair=repair)
        repairs_service.remove_work(repair=repair, work=work)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=None,
        responses={200: LoanerRepairDetailSerializer},
        tags=["loaner-repairs"],
    )
    @action(detail=True, methods=["post"], url_path="post")
    def post_document(self, request: Request, pk: str | None = None) -> Response:
        repair = self.get_object()
        posted = repairs_service.post(repair=repair, user=request.user)
        return Response(serialize_loaner_repair(posted, request=request))

    @extend_schema(
        request=None,
        responses={200: LoanerRepairDetailSerializer},
        tags=["loaner-repairs"],
    )
    @action(detail=True, methods=["post"], url_path="void")
    def void(self, request: Request, pk: str | None = None) -> Response:
        repair = self.get_object()
        voided = repairs_service.void(repair=repair, user=request.user)
        return Response(serialize_loaner_repair(voided, request=request))


class LoanerIssueViewSet(viewsets.GenericViewSet):
    """Разрешение выдач подмены: return / exchange / lost."""

    queryset = LoanerIssue.objects.select_related("item", "order__client")
    permission_classes = [CanIssueLoaner]
    http_method_names = ["post", "head", "options"]

    def get_object(self) -> LoanerIssue:
        return get_object_or_404(self.get_queryset(), pk=self.kwargs["pk"])

    @extend_schema(
        request=LoanerReturnSerializer,
        responses={200: LoanerIssueSerializer},
        tags=["loaner-issues"],
    )
    @action(detail=True, methods=["post"], url_path="return")
    def resolve_return(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        issue = self.get_object()
        serializer = LoanerReturnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated = issues_service.resolve_return(
            issue=issue,
            condition_on_return=data["condition_on_return"],
            deposit_action=data["deposit_action"],
            user=request.user,
            needs_repair=data.get("needs_repair", False),
            comment=data.get("comment", ""),
        )
        payload = serialize_loaner_issue(updated)
        payload["item"] = serialize_loaner_item(updated.item, request=request)
        if data["deposit_action"] == DepositAction.APPLY:
            payload.update(order_money_block(order=updated.order))
        return Response(payload)

    @extend_schema(
        request=LoanerExchangeSerializer,
        responses={200: LoanerIssueSerializer},
        tags=["loaner-issues"],
    )
    @action(detail=True, methods=["post"], url_path="exchange")
    def resolve_exchange(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        issue = self.get_object()
        serializer = LoanerExchangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = issues_service.resolve_exchange(
            issue=issue,
            user=request.user,
            comment=serializer.validated_data.get("comment", ""),
        )
        lot = (
            StockLot.objects.filter(
                source=LotSource.EXCHANGE,
                source_ref=f"order:{updated.order_id}",
            )
            .order_by("-id")
            .first()
        )
        payload = serialize_loaner_issue(updated)
        payload.update(order_money_block(order=updated.order))
        payload["lot_id"] = lot.pk if lot is not None else None
        return Response(payload)

    @extend_schema(
        request=LoanerLostSerializer,
        responses={200: LoanerIssueSerializer},
        tags=["loaner-issues"],
    )
    @action(detail=True, methods=["post"], url_path="lost")
    def resolve_lost(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        issue = self.get_object()
        serializer = LoanerLostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = issues_service.resolve_lost(
            issue=issue,
            comment=serializer.validated_data["comment"],
            user=request.user,
        )
        payload = serialize_loaner_issue(updated)
        payload["item"] = serialize_loaner_item(updated.item, request=request)
        return Response(payload)


@extend_schema(
    parameters=[
        OpenApiParameter("overdue", bool, required=False),
        OpenApiParameter("client", int, required=False),
        OpenApiParameter("page", int, required=False),
        OpenApiParameter("page_size", int, required=False),
    ],
    responses={200: LoanerOnHandRowSerializer(many=True)},
    tags=["reports"],
)
class LoanersOnHandReportView(APIView):
    """Подмены у клиентов: сроки и сумма залогов."""

    permission_classes = [CanViewLoanerFund]
    pagination_class = LoanerOnHandPagination

    def get(self, request: Request) -> Response:
        today = timezone.localdate()
        qs = LoanerIssue.objects.filter(
            resolution=LoanerResolution.PENDING,
        ).select_related("item", "order__client")

        client_raw = request.query_params.get("client")
        if client_raw:
            qs = qs.filter(order__client_id=int(client_raw))

        overdue_raw = request.query_params.get("overdue")
        if overdue_raw is not None and overdue_raw != "":
            overdue = overdue_raw.lower() in ("1", "true", "yes", "on")
            if overdue:
                qs = qs.filter(due_date__lt=today)
            else:
                qs = qs.filter(due_date__gte=today)

        qs = qs.order_by("due_date", "id")
        deposits = qs.aggregate(total=Coalesce(Sum("deposit_amount"), ZERO_MONEY))["total"]
        deposits_total = f"{deposits:.2f}" if deposits is not None else "0.00"

        rows = [
            {
                "issue_id": issue.pk,
                "item_id": issue.item_id,
                "inventory_no": issue.item.inventory_no,
                "client_id": issue.order.client_id,
                "client_name": issue.order.client.name,
                "order_id": issue.order_id,
                "order_number": issue.order.number,
                "issued_at": issue.issued_at,
                "due_date": issue.due_date,
                "deposit_amount": f"{issue.deposit_amount:.2f}",
                "overdue": issue.due_date < today,
            }
            for issue in qs
        ]

        paginator = self.pagination_class()
        page = paginator.paginate_queryset(rows, request, view=self)
        paginator.deposits_total = deposits_total
        serializer = LoanerOnHandRowSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)
