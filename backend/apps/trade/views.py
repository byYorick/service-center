from __future__ import annotations

import django_filters
from django.db.models import Count
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.clients.models import Client
from apps.common.catalog import apply_catalog_active_filter, hard_or_soft_delete
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.trade import selectors as trade_selectors
from apps.trade.models import Purchase, Sale, SaleItem, SaleReturn, Supplier
from apps.trade.permissions import (
    CanAddPurchase,
    CanAddSale,
    CanAddSaleReturn,
    CanAddSupplier,
    CanChangePurchase,
    CanChangeSale,
    CanDeactivateSupplier,
    CanDeletePurchase,
    CanDeleteSale,
    CanEditSupplier,
    CanViewPurchase,
    CanViewSale,
    CanVoidPurchase,
    CanVoidSale,
)
from apps.trade.serializers import (
    PendingPurchaseItemSerializer,
    PurchaseCreateSerializer,
    PurchaseDetailSerializer,
    PurchaseListSerializer,
    PurchaseUpdateSerializer,
    PurchaseVoidSerializer,
    SaleCreateSerializer,
    SaleDetailSerializer,
    SaleItemSerializer,
    SaleItemWriteSerializer,
    SaleListSerializer,
    SalePostSerializer,
    SaleReturnCreateSerializer,
    SaleReturnDetailSerializer,
    SaleUpdateSerializer,
    SaleVoidSerializer,
    SupplierSerializer,
    SupplierUpdateSerializer,
    SupplierWriteSerializer,
)
from apps.trade.services import purchases as purchases_service
from apps.trade.services import sales as sales_service
from apps.trade.services import suppliers as suppliers_service
from apps.trade.services.purchases import PurchaseItemInput
from apps.warehouse.models import Part, StockLot


class SupplierFilter(django_filters.FilterSet):
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = Supplier
        fields = ("is_active",)


@extend_schema_view(
    list=extend_schema(responses={200: SupplierSerializer}, tags=["suppliers"]),
    retrieve=extend_schema(responses={200: SupplierSerializer}, tags=["suppliers"]),
    create=extend_schema(
        request=SupplierWriteSerializer,
        responses={201: SupplierSerializer},
        tags=["suppliers"],
    ),
    partial_update=extend_schema(
        request=SupplierUpdateSerializer,
        responses={200: SupplierSerializer},
        tags=["suppliers"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["suppliers"]),
)
class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = SupplierFilter
    search_fields = ("name", "phone", "contact_person")
    ordering_fields = ("name", "created_at")
    ordering = ("name",)

    def get_permissions(self):
        if self.action == "create":
            return [CanAddSupplier()]
        if self.action in ("partial_update", "update"):
            return [CanEditSupplier()]
        if self.action == "destroy":
            return [CanDeactivateSupplier()]
        return [IsAuthenticated()]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = SupplierWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        supplier = suppliers_service.create_supplier(**serializer.validated_data)
        return Response(SupplierSerializer(supplier).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        supplier = self.get_object()
        serializer = SupplierUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = suppliers_service.update_supplier(
            supplier=supplier,
            **serializer.validated_data,
        )
        return Response(SupplierSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        supplier = self.get_object()
        hard_or_soft_delete(
            instance=supplier,
            request=request,
            deactivate=lambda obj: suppliers_service.deactivate_supplier(supplier=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class PurchaseFilter(django_filters.FilterSet):
    supplier = django_filters.NumberFilter(field_name="supplier_id")
    status = django_filters.CharFilter()
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = Purchase
        fields = ("supplier", "status", "date_from", "date_to")


def _build_item_inputs(raw_items: list[dict]) -> list[PurchaseItemInput]:
    result: list[PurchaseItemInput] = []
    for raw in raw_items:
        part = get_object_or_404(Part, pk=raw["part"])
        order = None
        order_id = raw.get("reserved_for_order")
        if order_id is not None:
            order = get_object_or_404(RepairOrder, pk=order_id)
        result.append(
            PurchaseItemInput(
                part=part,
                condition=raw["condition"],
                quantity=raw["quantity"],
                unit_cost=raw["unit_cost"],
                sale_price=raw.get("sale_price"),
                reserved_for_order=order,
            )
        )
    return result


def _purchase_detail(purchase: Purchase, request: Request) -> Response:
    purchase = (
        Purchase.objects.select_related("supplier", "created_by")
        .prefetch_related("items__part", "items__lot", "items__reserved_for_order")
        .get(pk=purchase.pk)
    )
    return Response(
        PurchaseDetailSerializer(purchase, context={"request": request}).data,
    )


@extend_schema_view(
    list=extend_schema(responses={200: PurchaseListSerializer}, tags=["purchases"]),
    retrieve=extend_schema(responses={200: PurchaseDetailSerializer}, tags=["purchases"]),
    create=extend_schema(
        request=PurchaseCreateSerializer,
        responses={201: PurchaseDetailSerializer},
        tags=["purchases"],
    ),
    partial_update=extend_schema(
        request=PurchaseUpdateSerializer,
        responses={200: PurchaseDetailSerializer},
        tags=["purchases"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["purchases"]),
)
class PurchaseViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = PurchaseFilter
    search_fields = ("document_number", "supplier__name")
    ordering_fields = ("date", "id")
    ordering = ("-date", "-id")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddPurchase()]
        if self.action in ("partial_update", "update", "post_document"):
            return [CanChangePurchase()]
        if self.action == "destroy":
            return [CanDeletePurchase()]
        if self.action == "void":
            return [CanVoidPurchase()]
        return [CanViewPurchase()]

    def get_queryset(self):
        qs = Purchase.objects.select_related("supplier", "created_by").prefetch_related(
            "items__part",
            "items__lot",
            "items__reserved_for_order",
        )
        if self.action == "list":
            return qs.annotate(items_count=Count("items"))
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return PurchaseListSerializer
        return PurchaseDetailSerializer

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = PurchaseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        supplier = get_object_or_404(Supplier, pk=data["supplier"])
        purchase = purchases_service.create_draft(
            supplier=supplier,
            user=request.user,
            items=_build_item_inputs(data["items"]),
            date_value=data.get("date"),
            document_number=data.get("document_number", ""),
            comment=data.get("comment", ""),
        )
        return Response(
            PurchaseDetailSerializer(
                Purchase.objects.select_related("supplier", "created_by")
                .prefetch_related("items__part", "items__lot", "items__reserved_for_order")
                .get(pk=purchase.pk),
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        purchase = self.get_object()
        serializer = PurchaseUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        supplier = None
        if "supplier" in data:
            supplier = get_object_or_404(Supplier, pk=data["supplier"])
        items = None
        if "items" in data:
            items = _build_item_inputs(data["items"])
        updated = purchases_service.update_draft(
            purchase=purchase,
            supplier=supplier,
            date_value=data.get("date"),
            document_number=data.get("document_number"),
            comment=data.get("comment"),
            items=items,
        )
        return _purchase_detail(updated, request)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        purchase = self.get_object()
        purchases_service.delete_draft(purchase=purchase)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=None,
        responses={200: PurchaseDetailSerializer},
        tags=["purchases"],
    )
    @action(detail=True, methods=["post"], url_path="post")
    def post_document(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        purchase = self.get_object()
        posted = purchases_service.post(purchase=purchase, user=request.user)
        return _purchase_detail(posted, request)

    @extend_schema(
        request=PurchaseVoidSerializer,
        responses={200: PurchaseDetailSerializer},
        tags=["purchases"],
    )
    @action(detail=True, methods=["post"], url_path="void")
    def void(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        purchase = self.get_object()
        serializer = PurchaseVoidSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        voided = purchases_service.void(
            purchase=purchase,
            user=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        return _purchase_detail(voided, request)

    @extend_schema(
        responses={
            501: {
                "type": "object",
                "properties": {
                    "detail": {"type": "string"},
                    "code": {"type": "string"},
                    "rule": {"type": "string"},
                    "fields": {"type": "object"},
                },
            }
        },
        tags=["purchases"],
    )
    @action(detail=True, methods=["post"], url_path="print-labels")
    def print_labels(self, request: Request, pk: str | None = None) -> Response:
        # TODO(слой 12): печать этикеток на приход.
        self.get_object()
        return Response(
            {
                "detail": "Печать этикеток закупок будет в слое 12",
                "code": "not_implemented",
                "rule": "",
                "fields": {},
            },
            status=status.HTTP_501_NOT_IMPLEMENTED,
        )

    @extend_schema(
        responses={200: PendingPurchaseItemSerializer(many=True)},
        tags=["purchases"],
    )
    @action(
        detail=False,
        methods=["get"],
        url_path=r"pending-for-order/(?P<order_id>[^/.]+)",
    )
    def pending_for_order(self, request: Request, order_id: str | None = None) -> Response:
        order = order_selectors.get_order_for_user(order_id=int(order_id), user=request.user)
        if order is None:
            return Response(
                {"detail": "Заказ-наряд не найден.", "code": "not_found", "rule": "", "fields": {}},
                status=status.HTTP_404_NOT_FOUND,
            )
        items = list(trade_selectors.pending_for_order(order=order))
        data = PendingPurchaseItemSerializer(
            items,
            many=True,
            context={"request": request},
        ).data
        return Response({"count": len(data), "results": data})


class SaleFilter(django_filters.FilterSet):
    client = django_filters.NumberFilter(field_name="client_id")
    created_by = django_filters.NumberFilter(field_name="created_by_id")
    status = django_filters.CharFilter()
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = Sale
        fields = ("client", "created_by", "status", "date_from", "date_to")


def _sale_detail(sale: Sale, request: Request) -> Response:
    sale = (
        Sale.objects.select_related("client", "created_by")
        .prefetch_related(
            "items__lot__part",
            "payments__user",
            "payments__cash_transaction",
            "returns__items",
        )
        .get(pk=sale.pk)
    )
    return Response(SaleDetailSerializer(sale, context={"request": request}).data)


@extend_schema_view(
    list=extend_schema(responses={200: SaleListSerializer}, tags=["sales"]),
    retrieve=extend_schema(responses={200: SaleDetailSerializer}, tags=["sales"]),
    create=extend_schema(
        request=SaleCreateSerializer,
        responses={201: SaleDetailSerializer},
        tags=["sales"],
    ),
    partial_update=extend_schema(
        request=SaleUpdateSerializer,
        responses={200: SaleDetailSerializer},
        tags=["sales"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["sales"]),
)
class SaleViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = SaleFilter
    search_fields = ("number", "client__name", "client__phone")
    ordering_fields = ("date", "number", "id")
    ordering = ("-date", "-id")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddSale()]
        if self.action in ("partial_update", "update", "items", "destroy_item", "post_document"):
            return [CanChangeSale()]
        if self.action == "destroy":
            return [CanDeleteSale()]
        if self.action == "void":
            return [CanVoidSale()]
        if self.action == "returns":
            return [CanAddSaleReturn()]
        return [CanViewSale()]

    def get_queryset(self):
        qs = Sale.objects.select_related("client", "created_by").prefetch_related(
            "items__lot__part",
            "payments__user",
            "payments__cash_transaction",
            "returns__items",
        )
        if self.action == "list":
            return qs.annotate(items_count=Count("items"))
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return SaleListSerializer
        return SaleDetailSerializer

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = SaleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        client = None
        client_id = data.get("client")
        if client_id is not None:
            client = get_object_or_404(Client, pk=client_id)
        sale = sales_service.create_draft(
            user=request.user,
            client=client,
            date_value=data.get("date"),
            discount=data.get("discount", "0.00"),
            comment=data.get("comment", ""),
        )
        return Response(
            SaleDetailSerializer(
                Sale.objects.select_related("client", "created_by")
                .prefetch_related("items", "payments", "returns")
                .get(pk=sale.pk),
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        sale = self.get_object()
        serializer = SaleUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        clear_client = "client" in data and data["client"] is None
        client = None
        if "client" in data and data["client"] is not None:
            client = get_object_or_404(Client, pk=data["client"])
        updated = sales_service.update_draft(
            sale=sale,
            client=client,
            clear_client=clear_client,
            date_value=data.get("date"),
            discount=data.get("discount"),
            comment=data.get("comment"),
        )
        return _sale_detail(updated, request)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        sale = self.get_object()
        sales_service.delete_draft(sale=sale)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=SaleItemWriteSerializer,
        responses={201: SaleItemSerializer},
        tags=["sales"],
    )
    @action(detail=True, methods=["post"], url_path="items")
    def items(self, request: Request, pk: str | None = None) -> Response:
        sale = self.get_object()
        serializer = SaleItemWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lot = get_object_or_404(StockLot, pk=data["lot"]) if data.get("lot") is not None else None
        part = get_object_or_404(Part, pk=data["part"]) if data.get("part") is not None else None
        created = sales_service.add_item(
            sale=sale,
            quantity=data["quantity"],
            lot=lot,
            part=part,
            price=data.get("price"),
        )
        ids = [item.pk for item in created]
        items_qs = SaleItem.objects.filter(pk__in=ids).select_related("lot__part")
        payload = SaleItemSerializer(
            items_qs,
            many=True,
            context={"request": request},
        ).data
        if len(payload) == 1:
            return Response(payload[0], status=status.HTTP_201_CREATED)
        return Response(
            {"count": len(payload), "results": payload},
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(responses={204: None}, tags=["sales"])
    @action(detail=True, methods=["delete"], url_path=r"items/(?P<item_id>[^/.]+)")
    def destroy_item(
        self,
        request: Request,
        pk: str | None = None,
        item_id: str | None = None,
    ) -> Response:
        sale = self.get_object()
        sale_item = get_object_or_404(SaleItem, pk=item_id, sale=sale)
        sales_service.remove_item(sale_item=sale_item)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=SalePostSerializer,
        responses={200: SaleDetailSerializer},
        tags=["sales"],
    )
    @action(detail=True, methods=["post"], url_path="post")
    def post_document(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        sale = self.get_object()
        serializer = SalePostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        posted = sales_service.post(
            sale=sale,
            user=request.user,
            method=serializer.validated_data["method"],
        )
        return _sale_detail(posted, request)

    @extend_schema(
        request=SaleVoidSerializer,
        responses={200: SaleDetailSerializer},
        tags=["sales"],
    )
    @action(detail=True, methods=["post"], url_path="void")
    def void(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        sale = self.get_object()
        serializer = SaleVoidSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        voided = sales_service.void(
            sale=sale,
            user=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        return _sale_detail(voided, request)

    @extend_schema(
        request=SaleReturnCreateSerializer,
        responses={201: SaleReturnDetailSerializer},
        tags=["sales"],
    )
    @action(detail=True, methods=["post"], url_path="returns")
    def returns(self, request: Request, pk: str | None = None) -> Response:
        # Idempotency-Key: TODO(общий слой) — механизм ещё не реализован в проекте.
        sale = self.get_object()
        serializer = SaleReturnCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        sale_return = sales_service.create_return(
            sale=sale,
            items=data["items"],
            user=request.user,
            method=data["method"],
            comment=data.get("comment", ""),
        )
        sale_return = (
            SaleReturn.objects.select_related("sale", "created_by")
            .prefetch_related("items")
            .get(pk=sale_return.pk)
        )
        return Response(
            SaleReturnDetailSerializer(sale_return, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        responses={
            501: {
                "type": "object",
                "properties": {
                    "detail": {"type": "string"},
                    "code": {"type": "string"},
                    "rule": {"type": "string"},
                    "fields": {"type": "object"},
                },
            }
        },
        tags=["sales"],
    )
    @action(detail=True, methods=["get"], url_path="receipt.pdf")
    def receipt_pdf(self, request: Request, pk: str | None = None) -> Response:
        # TODO(слой 13): товарный чек PDF.
        self.get_object()
        return Response(
            {
                "detail": "Товарный чек PDF будет в слое 13",
                "code": "not_implemented",
                "rule": "",
                "fields": {},
            },
            status=status.HTTP_501_NOT_IMPLEMENTED,
        )
