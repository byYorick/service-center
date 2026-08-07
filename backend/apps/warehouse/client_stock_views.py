"""API давальческого учёта (слой 07)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import django_filters
from django.apps import apps
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Client, Warehouse
from apps.common.pagination import StandardPagination
from apps.warehouse import selectors
from apps.warehouse.models import ClientReceipt, Part, StockLot
from apps.warehouse.permissions import (
    CanAddClientReceipt,
    CanOperateConsignment,
    CanTakeConsignmentForRepair,
    CanViewClientConsignmentReport,
    CanViewClientReceipt,
    user_can_view_cost,
)
from apps.warehouse.serializers import (
    ClientConsignmentReportSerializer,
    ClientReceiptCreateSerializer,
    ClientReceiptListSerializer,
    ClientReceiptSerializer,
    ClientStockMovementSerializer,
    ClientStockRowSerializer,
    ConsignmentTransferResponseSerializer,
    ReceiveRemovedSerializer,
    RemovedLotSerializer,
    ReturnToClientSerializer,
    TakeForRepairSerializer,
)
from apps.warehouse.services import consignment as consignment_service


def _get_repair_order(*, pk: int, client: Client):
    """Загрузка заказа без статического импорта apps.orders (AR-03)."""
    repair_order = apps.get_model("orders", "RepairOrder")
    return get_object_or_404(repair_order, pk=pk, client=client)


def _parse_optional_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    value = parse_datetime(raw)
    if value is None:
        # date-only → начало/конец дня не уточняем: parse как midnight UTC-naive
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            return None
    return value


class ClientReceiptFilter(django_filters.FilterSet):
    client = django_filters.NumberFilter(field_name="client_id")
    warehouse = django_filters.NumberFilter(field_name="warehouse_id")
    status = django_filters.CharFilter()
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = ClientReceipt
        fields = ("client", "warehouse", "status", "date_from", "date_to")


@extend_schema_view(
    list=extend_schema(responses={200: ClientReceiptListSerializer}, tags=["client-receipts"]),
    retrieve=extend_schema(responses={200: ClientReceiptSerializer}, tags=["client-receipts"]),
    create=extend_schema(
        request=ClientReceiptCreateSerializer,
        responses={201: ClientReceiptSerializer},
        tags=["client-receipts"],
    ),
)
class ClientReceiptViewSet(viewsets.ModelViewSet):
    queryset = ClientReceipt.objects.select_related(
        "client",
        "warehouse",
        "created_by",
    ).annotate(items_count=Count("items"))
    http_method_names = ["get", "post", "head", "options"]
    filterset_class = ClientReceiptFilter
    search_fields = ("document_number",)
    ordering_fields = ("date", "id")
    ordering = ("-date", "-id")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddClientReceipt()]
        return [CanViewClientReceipt()]

    def get_serializer_class(self):
        if self.action == "list":
            return ClientReceiptListSerializer
        return ClientReceiptSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action == "retrieve":
            return qs.prefetch_related("items__part", "items__lot")
        return qs

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = ClientReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        client = get_object_or_404(Client, pk=data["client"])
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"])
        items = []
        for line in data["items"]:
            part = get_object_or_404(Part, pk=line["part"])
            items.append(
                {
                    "part": part,
                    "quantity": line["quantity"],
                    "client_unit_price": line.get("client_unit_price", "0.00"),
                    "condition": line.get("condition", "new"),
                    "note": line.get("note", ""),
                }
            )
        receipt = consignment_service.receive_from_client(
            client=client,
            warehouse=warehouse,
            items=items,
            user=request.user,
            document_number=data.get("document_number") or "",
            document_date=data.get("date"),
            comment=data.get("comment") or "",
        )
        receipt = (
            ClientReceipt.objects.select_related("client", "warehouse", "created_by")
            .annotate(items_count=Count("items"))
            .prefetch_related("items__part", "items__lot")
            .get(pk=receipt.pk)
        )
        return Response(
            ClientReceiptSerializer(receipt).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["client-stock"])
class ClientStockViewSet(viewsets.ViewSet):
    """Остатки и операции давальческих по клиенту."""

    pagination_class = StandardPagination

    def get_permissions(self):
        if self.action in ("take_for_repair", "receive_removed"):
            return [CanTakeConsignmentForRepair()]
        if self.action == "return_to_client":
            return [CanOperateConsignment()]
        return [IsAuthenticated()]

    def get_paginator(self) -> StandardPagination:
        return StandardPagination()

    def _client(self) -> Client:
        return get_object_or_404(Client, pk=self.kwargs["client_pk"])

    @extend_schema(
        parameters=[
            OpenApiParameter("warehouse", int, required=False),
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
        ],
        responses={200: ClientStockRowSerializer(many=True)},
    )
    def list(self, request: Request, client_pk: int | None = None) -> Response:
        client = self._client()
        warehouse_id = request.query_params.get("warehouse")
        warehouse = get_object_or_404(Warehouse, pk=int(warehouse_id)) if warehouse_id else None
        can_cost = user_can_view_cost(request.user)
        rows = selectors.client_stock(client=client, warehouse=warehouse)
        payload = []
        for row in rows:
            item: dict[str, Any] = {
                "lot": row.lot.pk,
                "barcode": row.lot.barcode,
                "part": row.part_id,
                "part_article": row.part_article,
                "part_name": row.part_name,
                "warehouse": row.warehouse_id,
                "warehouse_name": row.warehouse_name,
                "warehouse_kind": row.warehouse_kind,
                "quantity": row.quantity,
                "is_sellable": selectors.lot_is_sellable(lot=row.lot),
                "unit_cost": f"{row.lot.unit_cost:.2f}" if can_cost else None,
            }
            payload.append(item)

        paginator = self.get_paginator()
        page = paginator.paginate_queryset(payload, request, view=self)
        serializer = ClientStockRowSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        parameters=[
            OpenApiParameter("warehouse", int, required=False),
            OpenApiParameter("date_from", str, required=False),
            OpenApiParameter("date_to", str, required=False),
            OpenApiParameter("ordering", str, required=False),
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
        ],
        responses={200: ClientStockMovementSerializer(many=True)},
    )
    @action(detail=False, methods=["get"], url_path="movements")
    def movements(self, request: Request, client_pk: int | None = None) -> Response:
        client = self._client()
        warehouse_id = request.query_params.get("warehouse")
        warehouse = get_object_or_404(Warehouse, pk=int(warehouse_id)) if warehouse_id else None
        date_from = _parse_optional_datetime(request.query_params.get("date_from"))
        date_to = _parse_optional_datetime(request.query_params.get("date_to"))
        period = None
        if date_from is not None or date_to is not None:
            start = date_from or datetime(1970, 1, 1, tzinfo=UTC)
            end = date_to or datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)
            period = (start, end)

        qs = selectors.client_movements(client=client, period=period, warehouse=warehouse)
        ordering = request.query_params.get("ordering") or "-created_at"
        allowed = {"created_at", "-created_at", "id", "-id"}
        if ordering in allowed:
            tiebreaker = "id" if ordering.lstrip("-") != "id" else "created_at"
            qs = qs.order_by(ordering, tiebreaker)

        paginator = self.get_paginator()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = ClientStockMovementSerializer(page if page is not None else qs, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        request=TakeForRepairSerializer,
        responses={201: ConsignmentTransferResponseSerializer},
    )
    @action(detail=False, methods=["post"], url_path="take-for-repair")
    def take_for_repair(self, request: Request, client_pk: int | None = None) -> Response:
        client = self._client()
        serializer = TakeForRepairSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lot = get_object_or_404(StockLot, pk=data["lot"])
        order = _get_repair_order(pk=data["order"], client=client)
        from_wh = None
        if data.get("from_warehouse") is not None:
            from_wh = get_object_or_404(Warehouse, pk=data["from_warehouse"])

        movements = consignment_service.take_for_repair(
            lot=lot,
            quantity=data["quantity"],
            order=order,
            user=request.user,
            from_warehouse=from_wh,
        )
        document_ref = f"repairorder:{order.pk}"
        return Response(
            ConsignmentTransferResponseSerializer(
                {"document_ref": document_ref, "movements": movements}
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=ReturnToClientSerializer,
        responses={201: ConsignmentTransferResponseSerializer},
    )
    @action(detail=False, methods=["post"], url_path="return")
    def return_to_client(self, request: Request, client_pk: int | None = None) -> Response:
        client = self._client()
        serializer = ReturnToClientSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lot = get_object_or_404(StockLot, pk=data["lot"])
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"], client=client)
        from_wh = None
        if data.get("from_warehouse") is not None:
            from_wh = get_object_or_404(Warehouse, pk=data["from_warehouse"])

        movements = consignment_service.return_to_client(
            lot=lot,
            quantity=data["quantity"],
            warehouse=warehouse,
            user=request.user,
            from_warehouse=from_wh,
        )
        document_ref = f"client_return:{lot.pk}"
        return Response(
            ConsignmentTransferResponseSerializer(
                {"document_ref": document_ref, "movements": movements}
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=ReceiveRemovedSerializer,
        responses={201: RemovedLotSerializer},
    )
    @action(detail=False, methods=["post"], url_path="receive-removed")
    def receive_removed(self, request: Request, client_pk: int | None = None) -> Response:
        client = self._client()
        serializer = ReceiveRemovedSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = _get_repair_order(pk=data["order"], client=client)
        part = get_object_or_404(Part, pk=data["part"])
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"], client=client)

        lot = consignment_service.receive_removed_part(
            order=order,
            part=part,
            quantity=data["quantity"],
            warehouse=warehouse,
            user=request.user,
            note=data.get("note") or "",
        )
        payload = {
            "id": lot.pk,
            "part": lot.part_id,
            "barcode": lot.barcode,
            "condition": lot.condition,
            "source": lot.source,
            "source_ref": lot.source_ref,
            "unit_cost": f"{lot.unit_cost:.2f}",
            "note": lot.note,
        }
        return Response(RemovedLotSerializer(payload).data, status=status.HTTP_201_CREATED)


@extend_schema(
    parameters=[
        OpenApiParameter("client", int, required=True),
        OpenApiParameter("date_from", str, required=False),
        OpenApiParameter("date_to", str, required=False),
        OpenApiParameter("warehouse", int, required=False),
    ],
    responses={200: ClientConsignmentReportSerializer},
    tags=["reports"],
)
class ClientConsignmentReportView(APIView):
    permission_classes = [CanViewClientConsignmentReport]

    def get(self, request: Request) -> Response:
        client_raw = request.query_params.get("client")
        if not client_raw:
            return Response(
                {
                    "detail": "Параметр client обязателен",
                    "code": "validation_error",
                    "rule": "",
                    "fields": {"client": ["Обязательное поле"]},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        client = get_object_or_404(Client, pk=int(client_raw))
        warehouse_id = request.query_params.get("warehouse")
        warehouse = get_object_or_404(Warehouse, pk=int(warehouse_id)) if warehouse_id else None
        date_from = _parse_optional_datetime(request.query_params.get("date_from"))
        date_to = _parse_optional_datetime(request.query_params.get("date_to"))

        report = selectors.client_consignment_report(
            client=client,
            period=(date_from, date_to),
            warehouse=warehouse,
        )
        payload = {
            "client": report.client,
            "period": {
                "from": date_from.isoformat() if date_from else None,
                "to": date_to.isoformat() if date_to else None,
            },
            "opening_balance": report.opening_balance,
            "receipts": report.receipts,
            "taken_for_repair": report.taken_for_repair,
            "issued_to_orders": report.issued_to_orders,
            "returned": report.returned,
            "closing_balance": report.closing_balance,
            "lines": [
                {
                    "lot": line.lot,
                    "part": line.part,
                    "part_article": line.part_article,
                    "part_name": line.part_name,
                    "opening": line.opening,
                    "receipts": line.receipts,
                    "taken_for_repair": line.taken_for_repair,
                    "issued_to_orders": line.issued_to_orders,
                    "returned": line.returned,
                    "closing": line.closing,
                }
                for line in report.lines
            ],
            "movements_sum": report.movements_sum,
        }
        return Response(ClientConsignmentReportSerializer(payload).data)
