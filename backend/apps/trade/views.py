from __future__ import annotations

import django_filters
from django.db.models import Count
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.utils import (
    OpenApiParameter,
    PolymorphicProxySerializer,
    extend_schema,
    extend_schema_view,
)
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.clients.models import Client
from apps.common.catalog import apply_catalog_active_filter, hard_or_soft_delete
from apps.common.idempotency import replayable
from apps.documents.models import DocumentType
from apps.loaners.models import LoanerItem
from apps.orders import selectors as order_selectors
from apps.orders.models import RepairOrder
from apps.printing.serializers import PrintAddressSerializer
from apps.trade import selectors as trade_selectors
from apps.trade.models import Purchase, Sale, SaleItem, SaleReturn, Supplier, Teardown, TeardownItem
from apps.trade.pagination import PurchaseListPagination, SaleListPagination
from apps.trade.permissions import (
    CanAddPurchase,
    CanAddSale,
    CanAddSaleReturn,
    CanAddSupplier,
    CanAddTeardown,
    CanChangePurchase,
    CanChangeSale,
    CanChangeTeardown,
    CanDeactivateSupplier,
    CanDeletePurchase,
    CanDeleteSale,
    CanDeleteTeardown,
    CanEditSupplier,
    CanViewPurchase,
    CanViewSale,
    CanViewSupplier,
    CanViewTeardown,
    CanVoidPurchase,
    CanVoidSale,
    CanVoidTeardown,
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
    SaleItemBatchSerializer,
    SaleItemSerializer,
    SaleItemWriteSerializer,
    SaleListSerializer,
    SalePostSerializer,
    SaleReturnCreateSerializer,
    SaleReturnDetailSerializer,
    SaleUpdateSerializer,
    SaleVoidSerializer,
    SupplierMatchSerializer,
    SupplierSerializer,
    SupplierUpdateSerializer,
    SupplierWriteSerializer,
    TeardownAllocationLineSerializer,
    TeardownAllocationPreviewSerializer,
    TeardownCreateSerializer,
    TeardownDetailSerializer,
    TeardownItemSerializer,
    TeardownItemUpdateSerializer,
    TeardownItemWriteSerializer,
    TeardownListSerializer,
    TeardownUpdateSerializer,
    TeardownVoidSerializer,
)
from apps.trade.services import purchases as purchases_service
from apps.trade.services import sales as sales_service
from apps.trade.services import suppliers as suppliers_service
from apps.trade.services import teardown as teardown_service
from apps.trade.services.placements import PlacementInput
from apps.trade.services.purchases import PurchaseItemInput
from apps.warehouse.models import Part, StockLot, StorageLocation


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
    search_fields = ("name", "phone", "contact_person", "website")
    ordering_fields = ("name", "created_at")
    ordering = ("name",)

    def get_permissions(self):
        if self.action == "create":
            return [CanAddSupplier()]
        if self.action in ("partial_update", "update"):
            return [CanEditSupplier()]
        if self.action == "destroy":
            return [CanDeactivateSupplier()]
        return [CanViewSupplier()]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    @extend_schema(
        request=SupplierMatchSerializer,
        responses={200: SupplierSerializer(many=True)},
        tags=["suppliers"],
    )
    @action(detail=False, methods=["post"], filter_backends=[], pagination_class=None)
    def matches(self, request: Request) -> Response:
        fields = SupplierMatchSerializer(data=request.data)
        fields.is_valid(raise_exception=True)
        matches = trade_selectors.matching_suppliers(**fields.validated_data)
        return Response(SupplierSerializer(matches, many=True).data)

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
    document_number = django_filters.CharFilter(lookup_expr="iexact")
    exclude_id = django_filters.NumberFilter(field_name="id", exclude=True)
    supplier = django_filters.NumberFilter(field_name="supplier_id")
    status = django_filters.CharFilter()
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")

    class Meta:
        model = Purchase
        fields = ("supplier", "status", "date_from", "date_to", "document_number", "exclude_id")


def _build_item_inputs(raw_items: list[dict]) -> list[PurchaseItemInput]:
    result: list[PurchaseItemInput] = []
    for raw in raw_items:
        part = get_object_or_404(Part, pk=raw["part"])
        order = None
        order_id = raw.get("reserved_for_order")
        if order_id is not None:
            order = get_object_or_404(RepairOrder, pk=order_id)
        placements = []
        for row in raw.get("placements") or []:
            placements.append(
                PlacementInput(
                    location=get_object_or_404(StorageLocation, pk=row["location"]),
                    quantity=row["quantity"],
                )
            )
        result.append(
            PurchaseItemInput(
                part=part,
                pack_size=raw.get("pack_size"),
                condition=raw.get("condition", "new"),
                quantity=raw["quantity"],
                unit_cost=raw["unit_cost"],
                sale_price=raw.get("sale_price"),
                reserved_for_order=order,
                placements=tuple(placements),
            )
        )
    return result


def _purchase_detail(purchase: Purchase, request: Request) -> Response:
    purchase = (
        Purchase.objects.select_related("supplier", "created_by")
        .prefetch_related(
            "items__part",
            "items__part__storage_locations",
            "items__lot",
            "items__reserved_for_order",
            "items__placements__location",
        )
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
    pagination_class = PurchaseListPagination
    filterset_class = PurchaseFilter
    search_fields = ("document_number", "supplier__name")
    ordering_fields = ("date", "id")
    ordering = ("-date", "-id")

    def get_permissions(self):
        if self.action in ("print_addresses", "print_labels"):
            from apps.printing.permissions import CanPrintLabels
            from apps.warehouse.permissions import CanViewStockLot

            return [CanViewPurchase(), CanPrintLabels(), CanViewStockLot()]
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
        qs = Purchase.objects.select_related("supplier", "created_by")
        if self.action == "list":
            return trade_selectors.annotate_purchase_totals(qs)
        return qs.prefetch_related(
            "items__part",
            "items__part__storage_locations",
            "items__lot",
            "items__reserved_for_order",
            "items__placements__location",
        )

    def get_serializer_class(self):
        if self.action == "list":
            return PurchaseListSerializer
        return PurchaseDetailSerializer

    @replayable()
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
                .prefetch_related(
                    "items__part",
                    "items__part__storage_locations",
                    "items__lot",
                    "items__reserved_for_order",
                    "items__placements__location",
                )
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
        if "charges" in data:
            from apps.warehouse.permissions import user_can_view_cost

            if not user_can_view_cost(request.user):
                self.permission_denied(request)
        updated = purchases_service.update_draft(
            charges=data.get("charges"),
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
    @replayable(access="get_object")
    def post_document(self, request: Request, pk: str | None = None) -> Response:
        purchase = self.get_object()
        posted = purchases_service.post(purchase=purchase, user=request.user)
        return _purchase_detail(posted, request)

    @extend_schema(
        request=PurchaseVoidSerializer,
        responses={200: PurchaseDetailSerializer},
        tags=["purchases"],
    )
    @action(detail=True, methods=["post"], url_path="void")
    @replayable(access="get_object")
    def void(self, request: Request, pk: str | None = None) -> Response:
        purchase = self.get_object()
        serializer = PurchaseVoidSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        voided = purchases_service.void(
            purchase=purchase,
            user=request.user,
            reason=serializer.validated_data.get("reason", ""),
        )
        return _purchase_detail(voided, request)

    @extend_schema(responses=PrintAddressSerializer(many=True), tags=["purchases"])
    @action(
        detail=True,
        methods=["get"],
        url_path="print-addresses",
        pagination_class=None,
        filter_backends=[],
    )
    def print_addresses(self, request, pk=None):
        from apps.printing.services.layouts import addresses
        from apps.trade.models import PurchaseStatus

        doc = self.get_object()
        rows = addresses(doc) if doc.status == PurchaseStatus.POSTED else []
        return Response(PrintAddressSerializer(rows, many=True).data)

    @extend_schema(
        responses={
            201: {
                "type": "object",
                "properties": {
                    "count": {"type": "integer"},
                    "results": {"type": "array", "items": {"type": "object"}},
                },
            }
        },
        tags=["purchases"],
    )
    @action(detail=True, methods=["post"], url_path="print-labels")
    @replayable(access="get_object")
    def print_labels(self, request: Request, pk: str | None = None) -> Response:
        from apps.common.exceptions import BusinessRuleViolation
        from apps.printing.models import LabelTemplate
        from apps.printing.serializers import PrintJobSerializer
        from apps.printing.services import jobs as jobs_service
        from apps.trade.models import PurchaseStatus

        purchase = self.get_object()
        if purchase.status != PurchaseStatus.POSTED:
            raise BusinessRuleViolation(
                "Печать этикеток доступна только для проведённой закупки",
                code="purchase_not_posted",
                rule="",
                fields={},
            )
        items = [
            (LabelTemplate.LOT, item.lot, 1)
            for item in purchase.items.select_related("lot", "lot__part")
            if item.lot_id is not None
        ]
        jobs = jobs_service.print_batch(items=items, user=request.user)
        return Response(
            {"count": len(jobs), "results": PrintJobSerializer(jobs, many=True).data},
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        parameters=[OpenApiParameter("order_id", int, OpenApiParameter.PATH)],
        responses={200: PendingPurchaseItemSerializer(many=True)},
        tags=["purchases"],
    )
    @action(
        detail=False,
        methods=["get"],
        url_path=r"pending-for-order/(?P<order_id>[0-9]+)",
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
    sale = trade_selectors.sale_details().get(pk=sale.pk)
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
    pagination_class = SaleListPagination
    filterset_class = SaleFilter
    search_fields = ("number", "client__name", "client__phone")
    ordering_fields = ("date", "number", "id")
    ordering = ("-date", "-id")

    def perform_content_negotiation(self, request: Request, force: bool = False):
        if self.action == "receipt_pdf":
            renderer = self.get_renderers()[0]
            return renderer, renderer.media_type
        return super().perform_content_negotiation(request, force=force)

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
        qs = Sale.objects.select_related("client", "created_by")
        if self.action == "list":
            return trade_selectors.annotate_sale_totals(qs)
        if self.action == "retrieve":
            return trade_selectors.sale_details()
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return SaleListSerializer
        return SaleDetailSerializer

    @replayable()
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
            expected_updated_at=data.get("expected_updated_at"),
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
        responses={
            201: PolymorphicProxySerializer(
                component_name="SaleItemAddResult",
                serializers=[SaleItemSerializer, SaleItemBatchSerializer],
                resource_type_field_name=None,
            )
        },
        tags=["sales"],
    )
    @action(detail=True, methods=["post"], url_path="items")
    @replayable(access="get_object")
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
            selection={row["lot"]: row["quantity"] for row in data.get("allocations", [])} or None,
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

    @extend_schema(
        parameters=[OpenApiParameter("item_id", int, OpenApiParameter.PATH)],
        responses={204: None},
        tags=["sales"],
    )
    @action(detail=True, methods=["delete"], url_path=r"items/(?P<item_id>[0-9]+)")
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
    @replayable(access="get_object")
    def post_document(self, request: Request, pk: str | None = None) -> Response:
        sale = self.get_object()
        serializer = SalePostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        posted = sales_service.post(
            sale=sale,
            user=request.user,
            method=serializer.validated_data["method"],
            expected_updated_at=serializer.validated_data.get("expected_updated_at"),
        )
        return _sale_detail(posted, request)

    @extend_schema(
        request=SaleVoidSerializer,
        responses={200: SaleDetailSerializer},
        tags=["sales"],
    )
    @action(detail=True, methods=["post"], url_path="void")
    @replayable(access="get_object")
    def void(self, request: Request, pk: str | None = None) -> Response:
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
    @replayable(access="get_object")
    def returns(self, request: Request, pk: str | None = None) -> Response:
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

    @extend_schema(responses={302: None}, tags=["sales"])
    @action(detail=True, methods=["get"], url_path=r"receipt\.pdf")
    def receipt_pdf(self, request: Request, pk: str | None = None) -> HttpResponseRedirect:
        sale = self.get_object()
        url = reverse(
            "documents-pdf",
            kwargs={"document_type": DocumentType.SALE_RECEIPT, "object_id": sale.pk},
        )
        return HttpResponseRedirect(url)


class TeardownFilter(django_filters.FilterSet):
    status = django_filters.CharFilter()
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")
    source_lot = django_filters.NumberFilter(field_name="source_lot_id")
    source_loaner_item = django_filters.NumberFilter(field_name="source_loaner_item_id")

    class Meta:
        model = Teardown
        fields = ("status", "date_from", "date_to", "source_lot", "source_loaner_item")


def _teardown_detail(teardown: Teardown, request: Request) -> Response:
    teardown = (
        Teardown.objects.select_related(
            "source_lot__part",
            "source_loaner_item__part",
            "created_by",
        )
        .prefetch_related("items__part", "items__lot")
        .get(pk=teardown.pk)
    )
    return Response(TeardownDetailSerializer(teardown, context={"request": request}).data)


@extend_schema_view(
    list=extend_schema(responses={200: TeardownListSerializer}, tags=["teardowns"]),
    retrieve=extend_schema(responses={200: TeardownDetailSerializer}, tags=["teardowns"]),
    create=extend_schema(
        request=TeardownCreateSerializer,
        responses={201: TeardownDetailSerializer},
        tags=["teardowns"],
    ),
    partial_update=extend_schema(
        request=TeardownUpdateSerializer,
        responses={200: TeardownDetailSerializer},
        tags=["teardowns"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["teardowns"]),
)
class TeardownViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = TeardownFilter
    search_fields = (
        "=id",
        "source_lot__part__article",
        "source_lot__part__name",
        "source_loaner_item__inventory_no",
        "source_loaner_item__part__article",
        "source_loaner_item__part__name",
    )
    ordering_fields = ("date", "id")
    ordering = ("-date", "-id")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddTeardown()]
        if self.action in (
            "partial_update",
            "update",
            "items",
            "manage_item",
            "post_document",
        ):
            return [CanChangeTeardown()]
        if self.action == "destroy":
            return [CanDeleteTeardown()]
        if self.action == "void":
            return [CanVoidTeardown()]
        return [CanViewTeardown()]

    def get_queryset(self):
        qs = Teardown.objects.select_related(
            "source_lot__part",
            "source_loaner_item__part",
            "created_by",
        ).prefetch_related("items__part", "items__lot")
        if self.action == "list":
            return qs.annotate(items_count=Count("items"))
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return TeardownListSerializer
        return TeardownDetailSerializer

    @replayable()
    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = TeardownCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        source_lot = None
        source_loaner = None
        if data.get("source_lot") is not None:
            source_lot = get_object_or_404(StockLot, pk=data["source_lot"])
        if data.get("source_loaner_item") is not None:
            source_loaner = get_object_or_404(LoanerItem, pk=data["source_loaner_item"])
        teardown = teardown_service.create_draft(
            user=request.user,
            source_lot=source_lot,
            source_loaner_item=source_loaner,
            date_value=data.get("date"),
            comment=data.get("comment", ""),
        )
        return Response(
            TeardownDetailSerializer(
                Teardown.objects.select_related(
                    "source_lot__part",
                    "source_loaner_item__part",
                    "created_by",
                )
                .prefetch_related("items")
                .get(pk=teardown.pk),
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        teardown = self.get_object()
        serializer = TeardownUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated = teardown_service.update_draft(
            teardown=teardown,
            date_value=data.get("date"),
            comment=data.get("comment"),
        )
        return _teardown_detail(updated, request)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        teardown = self.get_object()
        teardown_service.delete_draft(teardown=teardown)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        request=TeardownItemWriteSerializer,
        responses={201: TeardownItemSerializer},
        tags=["teardowns"],
    )
    @action(detail=True, methods=["post"], url_path="items")
    @replayable(access="get_object")
    def items(self, request: Request, pk: str | None = None) -> Response:
        teardown = self.get_object()
        serializer = TeardownItemWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        part = get_object_or_404(Part, pk=data["part"])
        item = teardown_service.add_item(
            teardown=teardown,
            part=part,
            quantity=data["quantity"],
            estimated_value=data["estimated_value"],
        )
        item = TeardownItem.objects.select_related("part", "lot").get(pk=item.pk)
        return Response(
            TeardownItemSerializer(item, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        parameters=[OpenApiParameter("item_id", int, OpenApiParameter.PATH)],
        methods=["PATCH"],
        request=TeardownItemUpdateSerializer,
        responses={200: TeardownItemSerializer},
        tags=["teardowns"],
    )
    @extend_schema(
        parameters=[OpenApiParameter("item_id", int, OpenApiParameter.PATH)],
        methods=["DELETE"],
        responses={204: None},
        tags=["teardowns"],
    )
    @action(detail=True, methods=["patch", "delete"], url_path=r"items/(?P<item_id>[0-9]+)")
    def manage_item(
        self,
        request: Request,
        pk: str | None = None,
        item_id: str | None = None,
    ) -> Response:
        teardown = self.get_object()
        item = get_object_or_404(TeardownItem, pk=item_id)
        if request.method == "DELETE":
            teardown_service.remove_item(teardown=teardown, item=item)
            return Response(status=status.HTTP_204_NO_CONTENT)

        serializer = TeardownItemUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated = teardown_service.update_item(
            teardown=teardown,
            item=item,
            quantity=data.get("quantity"),
            estimated_value=data.get("estimated_value"),
        )
        updated = TeardownItem.objects.select_related("part", "lot").get(pk=updated.pk)
        return Response(TeardownItemSerializer(updated, context={"request": request}).data)

    @extend_schema(
        responses={200: TeardownAllocationPreviewSerializer},
        tags=["teardowns"],
    )
    @action(detail=True, methods=["get"], url_path="allocation-preview")
    def allocation_preview(self, request: Request, pk: str | None = None) -> Response:
        from apps.warehouse.permissions import user_can_view_cost

        teardown = self.get_object()
        lines = teardown_service.preview_allocation(teardown=teardown)
        can_cost = user_can_view_cost(request.user)
        serialized_lines = TeardownAllocationLineSerializer(
            [
                {
                    "item_id": line.item_id,
                    "part_id": line.part_id,
                    "quantity": line.quantity,
                    "estimated_value": line.estimated_value,
                    "allocated_cost": line.allocated_cost,
                    "unit_cost": line.unit_cost,
                    "is_scrap": line.is_scrap,
                }
                for line in lines
            ],
            many=True,
        ).data
        if not can_cost:
            for row in serialized_lines:
                row["allocated_cost"] = None
                row["unit_cost"] = None
        return Response(
            {
                "source_cost": f"{teardown.source_cost:.2f}" if can_cost else None,
                "lines": serialized_lines,
            }
        )

    @extend_schema(
        request=None,
        responses={200: TeardownDetailSerializer},
        tags=["teardowns"],
    )
    @action(detail=True, methods=["post"], url_path="post")
    @replayable(access="get_object")
    def post_document(self, request: Request, pk: str | None = None) -> Response:
        teardown = self.get_object()
        posted = teardown_service.post(teardown=teardown, user=request.user)
        return _teardown_detail(posted, request)

    @extend_schema(
        request=TeardownVoidSerializer,
        responses={200: TeardownDetailSerializer},
        tags=["teardowns"],
    )
    @action(detail=True, methods=["post"], url_path="void")
    @replayable(access="get_object")
    def void(self, request: Request, pk: str | None = None) -> Response:
        teardown = self.get_object()
        serializer = TeardownVoidSerializer(data=request.data or {})
        serializer.is_valid(raise_exception=True)
        voided = teardown_service.void(
            teardown=teardown,
            user=request.user,
            reason=serializer.validated_data["reason"],
        )
        return _teardown_detail(voided, request)
