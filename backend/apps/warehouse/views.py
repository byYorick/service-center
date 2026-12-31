from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any

import django_filters
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers as drf_serializers
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.request import Request
from rest_framework.response import Response

from apps.clients.models import Client, Warehouse, WarehouseKind
from apps.common.catalog import apply_catalog_active_filter, hard_or_soft_delete
from apps.common.idempotency import replayable
from apps.common.pagination import StandardPagination
from apps.warehouse import component_selectors, location_selectors, purchase_selectors, selectors
from apps.warehouse.component_serializers import ComponentFilterSerializer, VendorCodeSerializer
from apps.warehouse.models import Inventory, Part, PartCategory, StockLot, StorageLocation
from apps.warehouse.permissions import (
    CanAddInventory,
    CanAddPart,
    CanAddPartCategory,
    CanChangeInventory,
    CanDeactivatePart,
    CanDeactivatePartCategory,
    CanEditPart,
    CanEditPartCategory,
    CanOperateStock,
    CanViewInventory,
    CanViewPart,
    CanViewPartCategory,
    CanViewStockLot,
    user_can_view_cost,
)
from apps.warehouse.serializers import (
    CreatedPartSerializer,
    InventoryApplyResponseSerializer,
    InventoryCreateSerializer,
    InventoryItemSerializer,
    InventoryLineWriteSerializer,
    InventoryListSerializer,
    InventorySerializer,
    LotListSerializer,
    LotSerializer,
    PartCategorySerializer,
    PartCategoryUpdateSerializer,
    PartCategoryWriteSerializer,
    PartLotSerializer,
    PartSerializer,
    PartUpdateSerializer,
    PartWriteSerializer,
    PickPreviewSerializer,
    PurchaseOptionFilterSerializer,
    PurchaseOptionSerializer,
    StockMovementSerializer,
    StockOpeningResultSerializer,
    StockOpeningSerializer,
    StockRowSerializer,
    StockTransferResponseSerializer,
    StockTransferSerializer,
    StockWriteOffBatchSerializer,
    StockWriteOffSerializer,
)
from apps.warehouse.services import catalog as catalog_service
from apps.warehouse.services import inventory as inventory_service
from apps.warehouse.services import stock as stock_service
from apps.warehouse.services.part_cards import link_vendor_code
from apps.warehouse.services.storage_locations import validate_location


def _query_id(request: Request, name: str) -> int | None:
    raw = request.query_params.get(name)
    if not raw:
        return None
    validator = drf_serializers.Serializer()
    validator.fields[name] = drf_serializers.IntegerField(min_value=1, max_value=2**63 - 1)
    return validator.run_validation({name: raw})[name]


def _warehouse_param(request: Request) -> Warehouse | None:
    warehouse = _query_id(request, "warehouse")
    return get_object_or_404(Warehouse, pk=warehouse) if warehouse is not None else None


def _parse_owner_query(request: Request, *, default: object | None = selectors.OWNER_ANY):
    """
    owner omit → OWNER_ANY; owner пустой/null → сервис (None); иначе Client.
    """
    if "owner" not in request.query_params:
        return default
    raw = request.query_params.get("owner")
    if raw is None or raw == "" or raw.lower() == "null":
        return None
    return get_object_or_404(Client, pk=_query_id(request, "owner"))


def _parse_bool(value: str | None, *, default: bool) -> bool:
    if value is None:
        return default
    return value.lower() in ("1", "true", "yes", "on")


def _location_param(request: Request, warehouse: Warehouse | None) -> StorageLocation | None:
    location_id = _query_id(request, "location")
    if location_id is None:
        return None
    location = get_object_or_404(StorageLocation, pk=location_id)
    if warehouse is not None:
        validate_location(warehouse, location)
    return location


def _optional_location(data: dict, key: str = "location") -> StorageLocation | None:
    location_id = data.get(key)
    return get_object_or_404(StorageLocation, pk=location_id) if location_id is not None else None


def _enrich_lot(
    lot: StockLot,
    *,
    warehouse: Warehouse | None = None,
    owner: object | Client | None = selectors.OWNER_ANY,
    include_movements: bool = False,
    location: StorageLocation | None = None,
    available_only: bool = False,
) -> StockLot:
    lot.balance = selectors.lot_balance(  # type: ignore[attr-defined]
        lot,
        warehouse=warehouse,
        owner=owner,
        location=location,
        available_only=available_only,
    )
    placements = selectors.lot_placements(
        lot,
        warehouse=warehouse,
        owner=owner,
        location=location,
        available_only=available_only,
    )
    lot.placements = [  # type: ignore[attr-defined]
        {
            "warehouse_id": p.warehouse_id,
            "warehouse_name": p.warehouse_name,
            "owner_id": p.owner_id,
            "owner_name": p.owner_name,
            "quantity": p.quantity,
        }
        for p in placements
    ]
    if include_movements:
        lot._api_movements = list(selectors.movement_history(lot=lot))  # noqa: SLF001
    return lot


class PartCategoryFilter(django_filters.FilterSet):
    parent = django_filters.NumberFilter(field_name="parent_id")
    parent__isnull = django_filters.BooleanFilter(field_name="parent", lookup_expr="isnull")
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = PartCategory
        fields = ("parent", "parent__isnull", "is_active")


class PartFilter(django_filters.FilterSet):
    manufacturer = django_filters.NumberFilter(field_name="manufacturer_id")
    package = django_filters.CharFilter(lookup_expr="iexact", max_length=80)
    identifier = django_filters.CharFilter(method="filter_identifier", max_length=128)

    def filter_identifier(self, queryset, name, value):
        return component_selectors.filter_identifier(queryset, value)

    category = django_filters.NumberFilter(method="filter_category")

    def filter_category(self, queryset, name, value):
        return component_selectors.filter_category(queryset, value)

    is_active = django_filters.BooleanFilter()

    class Meta:
        model = Part
        fields = ("category", "is_active", "manufacturer", "package", "identifier")


class InventoryFilter(django_filters.FilterSet):
    warehouse = django_filters.NumberFilter(field_name="warehouse_id")
    status = django_filters.CharFilter()

    class Meta:
        model = Inventory
        fields = ("warehouse", "status")


class StockPagination(StandardPagination):
    """Пагинация остатков с полем stock_value (BR-12 / BR-39)."""

    def get_paginated_response(self, data: list[Any]) -> Response:
        stock_value = getattr(self, "stock_value", None)
        return Response(
            {
                "count": self.page.paginator.count,
                "next": self.get_next_link(),
                "previous": self.get_previous_link(),
                "stock_value": stock_value,
                "results": data,
            }
        )


@extend_schema_view(
    list=extend_schema(responses={200: PartCategorySerializer}, tags=["part-categories"]),
    retrieve=extend_schema(responses={200: PartCategorySerializer}, tags=["part-categories"]),
    create=extend_schema(
        request=PartCategoryWriteSerializer,
        responses={201: PartCategorySerializer},
        tags=["part-categories"],
    ),
    partial_update=extend_schema(
        request=PartCategoryUpdateSerializer,
        responses={200: PartCategorySerializer},
        tags=["part-categories"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["part-categories"]),
)
class PartCategoryViewSet(viewsets.ModelViewSet):
    queryset = PartCategory.objects.select_related("parent").all()
    serializer_class = PartCategorySerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = PartCategoryFilter
    search_fields = ("name",)
    ordering_fields = ("name", "created_at")
    ordering = ("name",)

    def get_permissions(self):
        if self.action == "create":
            return [CanAddPartCategory()]
        if self.action in ("partial_update", "update"):
            return [CanEditPartCategory()]
        if self.action == "destroy":
            return [CanDeactivatePartCategory()]
        return [CanViewPartCategory()]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = PartCategoryWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        parent_id = data.pop("parent_id", None)
        parent = get_object_or_404(PartCategory, pk=parent_id) if parent_id is not None else None
        category = catalog_service.create_part_category(parent=parent, **data)
        return Response(
            PartCategorySerializer(category).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        category = self.get_object()
        serializer = PartCategoryUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        set_parent = "parent_id" in data
        parent = None
        if set_parent:
            parent_id = data.pop("parent_id")
            parent = (
                get_object_or_404(PartCategory, pk=parent_id) if parent_id is not None else None
            )
        updated = catalog_service.update_part_category(
            category=category,
            parent=parent,
            set_parent=set_parent,
            **data,
        )
        return Response(PartCategorySerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        category = self.get_object()
        hard_or_soft_delete(
            instance=category,
            request=request,
            deactivate=lambda obj: catalog_service.deactivate_part_category(category=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    list=extend_schema(
        parameters=[ComponentFilterSerializer],
        responses={200: PartSerializer},
        tags=["parts"],
    ),
    retrieve=extend_schema(responses={200: PartSerializer}, tags=["parts"]),
    create=extend_schema(
        request=PartWriteSerializer,
        responses={201: CreatedPartSerializer},
        tags=["parts"],
    ),
    partial_update=extend_schema(
        request=PartUpdateSerializer,
        responses={200: CreatedPartSerializer},
        tags=["parts"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["parts"]),
)
class PartViewSet(viewsets.ModelViewSet):
    queryset = Part.objects.select_related("category", "manufacturer").all()
    serializer_class = PartSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = PartFilter
    search_fields = (
        "article",
        "sku",
        "name",
        "mpn",
        "markings__key",
        "manufacturer__name",
        "vendor_codes__vendor_sku",
    )
    ordering_fields = ("article", "name", "sale_price", "created_at", "available")
    ordering = ("article",)

    def get_permissions(self):
        if self.action == "link_vendor":
            return [CanViewPart(), CanEditPart()]
        if self.action == "create":
            return [CanAddPart()]
        if self.action in ("partial_update", "update"):
            return [CanEditPart()]
        if self.action == "destroy":
            return [CanDeactivatePart()]
        return [CanViewPart()]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action in {"list", "retrieve"}:
            return queryset.prefetch_related("parameters__definition")
        return queryset

    def list(self, request: Request, *args, **kwargs) -> Response:
        items = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(items)
        if self.catalog_filters.get("with_stock"):
            stock = location_selectors.stock_at_locations(page)
            for part in page:
                part.catalog_stock = stock[part.pk]
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    def filter_queryset(self, queryset):
        data = {}
        if self.action == "list":
            filters = ComponentFilterSerializer(data=self.request.query_params)
            filters.is_valid(raise_exception=True)
            data = filters.validated_data
            self.catalog_filters = data
        stock_status = data.get("stock_status")
        order = self.request.query_params.get("ordering", "").split(",")
        order_stock = any(field.strip().lstrip("-") == "available" for field in order)
        if stock_status or order_stock or data.get("with_stock"):
            self.check_stock_filter_permission()
        if stock_status or order_stock:
            queryset = selectors.with_catalog_availability(queryset, stock_status)
        filtered = super().filter_queryset(queryset)
        if self.action == "list":
            if order_stock:
                filtered = filtered.order_by(*filtered.query.order_by, "pk")
            filtered = component_selectors.filter_parameter(filtered, data)
            available = data.get("available_only", False)
            location_id = data.get("stock_location")
            if available or location_id is not None:
                self.check_stock_filter_permission()
                location = (
                    get_object_or_404(StorageLocation, pk=location_id) if location_id else None
                )
                lots = selectors.filter_lots(
                    location=location,
                    available_only=available,
                    only_positive=True,
                    owner=None if available else selectors.OWNER_ANY,
                )
                filtered = filtered.filter(pk__in=lots.order_by().values("part_id"))

        return apply_catalog_active_filter(filtered, self.request)

    @extend_schema(
        parameters=[PurchaseOptionFilterSerializer],
        responses={200: PurchaseOptionSerializer(many=True)},
        tags=["parts"],
    )
    @action(detail=False, methods=["get"], url_path="purchase-options", filter_backends=[])
    def purchase_options(self, request):
        filters = PurchaseOptionFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        options = purchase_selectors.purchase_options(self.get_queryset(), filters.validated_data)
        page = self.paginate_queryset(options)
        rows = purchase_selectors.purchase_rows(
            page, show_stock=CanViewStockLot().has_permission(request, self)
        )
        return self.get_paginated_response(PurchaseOptionSerializer(rows, many=True).data)

    @extend_schema(
        request=VendorCodeSerializer, responses={200: VendorCodeSerializer}, tags=["parts"]
    )
    @action(detail=True, methods=["post"], url_path="vendor-codes", filter_backends=[])
    def link_vendor(self, request, pk=None):
        part = self.get_object()
        serializer = VendorCodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        code = link_vendor_code(part_id=part.pk, **serializer.validated_data)
        return Response(VendorCodeSerializer(code).data)

    def check_stock_filter_permission(self):
        permission = CanViewStockLot()
        if not permission.has_permission(self.request, self):
            self.permission_denied(self.request, message=permission.message)

    def _check_cell_permissions(self, request: Request, data: dict) -> None:
        by_resistance = data.get("card", {}).get("cell_by_resistance")
        if by_resistance or data.get("cell_code") or data.get("generate_cell"):
            for permission in (CanViewStockLot(), CanOperateStock()):
                if not permission.has_permission(request, self):
                    self.permission_denied(request, message=permission.message)

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = PartWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        category_id = data.pop("category_id", None)
        category = (
            get_object_or_404(PartCategory, pk=category_id) if category_id is not None else None
        )
        self._check_cell_permissions(request, data)
        part = catalog_service.create_part(category=category, **data)
        return Response(CreatedPartSerializer(part).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        part = self.get_object()
        serializer = PartUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        self._check_cell_permissions(request, data)
        set_category = "category_id" in data
        category = None
        if set_category:
            category_id = data.pop("category_id")
            category = (
                get_object_or_404(PartCategory, pk=category_id) if category_id is not None else None
            )
        updated = catalog_service.update_part(
            part=part,
            category=category,
            set_category=set_category,
            **data,
        )
        return Response(CreatedPartSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        part = self.get_object()
        hard_or_soft_delete(
            instance=part,
            request=request,
            deactivate=lambda obj: catalog_service.deactivate_part(part=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        parameters=[
            OpenApiParameter("warehouse", int, required=False),
            OpenApiParameter("owner", str, required=False),
            OpenApiParameter("condition", str, required=False),
            OpenApiParameter("only_positive", bool, required=False),
            OpenApiParameter("location", int, required=False),
            OpenApiParameter("available_only", bool, required=False),
        ],
        responses={200: PartLotSerializer(many=True)},
        tags=["parts"],
    )
    @action(detail=True, methods=["get"], url_path="lots")
    def lots(self, request: Request, pk: str | None = None) -> Response:
        part = self.get_object()
        warehouse = _warehouse_param(request)
        location = _location_param(request, warehouse)
        available_only = _parse_bool(request.query_params.get("available_only"), default=False)
        owner = _parse_owner_query(request)
        condition = request.query_params.get("condition") or None
        only_positive = _parse_bool(request.query_params.get("only_positive"), default=True)

        qs = selectors.filter_lots(
            part=part,
            warehouse=warehouse,
            owner=owner,
            condition=condition,
            only_positive=only_positive,
            location=location,
            available_only=available_only,
        ).order_by("received_at", "id")

        page = self.paginate_queryset(qs)
        lots = page if page is not None else list(qs)
        enriched = [
            _enrich_lot(
                lot,
                warehouse=warehouse,
                owner=owner,
                location=location,
                available_only=available_only,
            )
            for lot in lots
        ]
        serializer = PartLotSerializer(enriched, many=True, context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(
            {
                "count": len(enriched),
                "next": None,
                "previous": None,
                "results": serializer.data,
            }
        )


@extend_schema_view(
    list=extend_schema(responses={200: LotListSerializer}, tags=["lots"]),
    retrieve=extend_schema(responses={200: LotSerializer}, tags=["lots"]),
)
class LotViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = StockLot.objects.select_related(
        "part",
        "teardown_item__teardown",
    ).all()
    serializer_class = LotListSerializer
    http_method_names = ["get", "head", "options"]
    search_fields = ("barcode", "part__article", "part__name")
    ordering_fields = ("received_at", "id")
    ordering = ("-received_at", "id")

    def get_permissions(self):
        if self.action == "pick_preview":
            return [CanOperateStock()]
        return [CanViewStockLot()]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != "list":
            return qs

        request = self.request
        part_id = _query_id(request, "part")
        part = get_object_or_404(Part, pk=part_id) if part_id is not None else None
        warehouse = _warehouse_param(request)
        location = _location_param(request, warehouse)
        available_only = _parse_bool(request.query_params.get("available_only"), default=False)
        owner = _parse_owner_query(request)
        condition = request.query_params.get("condition") or None
        source = request.query_params.get("source") or None
        only_positive = _parse_bool(request.query_params.get("only_positive"), default=False)
        search = request.query_params.get("search", "")

        return selectors.filter_lots(
            part=part,
            warehouse=warehouse,
            owner=owner,
            condition=condition,
            source=source,
            search=search,
            only_positive=only_positive,
            location=location,
            available_only=available_only,
        )

    def list(self, request: Request, *args, **kwargs) -> Response:
        warehouse = _warehouse_param(request)
        location = _location_param(request, warehouse)
        available_only = _parse_bool(request.query_params.get("available_only"), default=False)
        owner = _parse_owner_query(request)
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        lots = page if page is not None else list(queryset)
        enriched = [
            _enrich_lot(
                lot,
                warehouse=warehouse,
                owner=owner,
                location=location,
                available_only=available_only,
            )
            for lot in lots
        ]
        serializer = LotListSerializer(enriched, many=True, context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request: Request, *args, **kwargs) -> Response:
        lot = _enrich_lot(self.get_object(), include_movements=True)
        return Response(LotSerializer(lot, context={"request": request}).data)

    @extend_schema(
        parameters=[
            OpenApiParameter("quantity", str, required=True),
            OpenApiParameter("warehouse", int, required=True),
            OpenApiParameter("condition", str, required=False),
            OpenApiParameter("owner", str, required=False),
            OpenApiParameter("location", int, required=False),
            OpenApiParameter("available_only", bool, required=False),
        ],
        responses={200: PickPreviewSerializer},
        tags=["lots"],
    )
    @action(detail=True, methods=["get"], url_path="pick-preview")
    def pick_preview(self, request: Request, pk: str | None = None) -> Response:
        lot = self.get_object()
        quantity = request.query_params.get("quantity")
        warehouse_id = request.query_params.get("warehouse")
        if not quantity or not warehouse_id:
            return Response(
                {
                    "detail": "Параметры quantity и warehouse обязательны",
                    "code": "validation_error",
                    "rule": "",
                    "fields": {
                        "quantity": ["Обязательное поле"] if not quantity else [],
                        "warehouse": ["Обязательное поле"] if not warehouse_id else [],
                    },
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        warehouse = get_object_or_404(Warehouse, pk=_query_id(request, "warehouse"))
        condition = request.query_params.get("condition") or None
        owner = _parse_owner_query(request, default=None)

        allocations = stock_service.pick_lots_fifo(
            part=lot.part,
            warehouse=warehouse,
            quantity=quantity,
            condition=condition,
            owner=owner,
            location=_location_param(request, warehouse),
            available_only=_parse_bool(request.query_params.get("available_only"), default=True),
        )
        can_cost = user_can_view_cost(request.user)
        payload = {
            "allocations": [
                {
                    "lot_id": a.lot.pk,
                    "barcode": a.lot.barcode,
                    "condition": a.lot.condition,
                    "quantity": a.quantity,
                    **({"unit_cost": f"{a.lot.unit_cost:.2f}"} if can_cost else {}),
                }
                for a in allocations
            ],
            "total": Decimal(str(quantity)),
        }
        return Response(PickPreviewSerializer(payload).data)


@extend_schema(tags=["stock"])
class StockViewSet(viewsets.ViewSet):
    pagination_class = StockPagination

    def get_permissions(self):
        if self.action in ("transfers", "write_offs", "write_off_batch", "openings"):
            return [CanOperateStock()]
        return [CanViewStockLot()]

    def get_paginator(self) -> StockPagination:
        return StockPagination()

    @extend_schema(
        parameters=[
            OpenApiParameter("warehouse", int, required=False),
            OpenApiParameter("part", int, required=False),
            OpenApiParameter("owner", str, required=False),
            OpenApiParameter("condition", str, required=False),
            OpenApiParameter("category", int, required=False),
            OpenApiParameter("only_below_min", bool, required=False),
            OpenApiParameter("only_below_available_min", bool, required=False),
            OpenApiParameter("search", str, required=False),
            OpenApiParameter("page", int, required=False),
            OpenApiParameter("page_size", int, required=False),
            OpenApiParameter("location", int, required=False),
        ],
        responses={200: StockRowSerializer(many=True)},
    )
    def list(self, request: Request) -> Response:
        warehouse = _warehouse_param(request)
        location = _location_param(request, warehouse)
        owner = _parse_owner_query(request)
        condition = request.query_params.get("condition") or None
        part_id = _query_id(request, "part")
        part_ids = [part_id] if part_id is not None else None
        category_id = _query_id(request, "category")
        only_below_min = _parse_bool(request.query_params.get("only_below_min"), default=False)
        only_below_available_min = _parse_bool(
            request.query_params.get("only_below_available_min"), default=False
        )
        if only_below_available_min and warehouse is None and location is None:
            warehouse = selectors.replenishment_warehouse()
        if only_below_available_min and owner is selectors.OWNER_ANY:
            owner = None
        search = request.query_params.get("search", "")
        can_cost = user_can_view_cost(request.user)

        scope = dict(
            warehouse=warehouse,
            owner=owner,
            condition=condition,
            category_id=category_id,
            search=search,
            part_ids=part_ids,
            location=location,
        )
        paginator = self.get_paginator()
        can_filter_min = owner is None and (warehouse is not None or location is not None)
        if only_below_available_min and not can_filter_min:
            page = paginator.paginate_queryset([], request, view=self)
        elif only_below_min or only_below_available_min:
            rows = selectors.stock_by_part(
                **scope,
                only_below_min=only_below_min,
                only_below_available_min=only_below_available_min,
                with_cost_avg=can_cost,
            )
            page = paginator.paginate_queryset(rows, request, view=self)
        else:
            scope["part_ids"] = paginator.paginate_queryset(
                selectors.stock_part_ids(**scope), request, view=self
            )
            page = selectors.stock_by_part(**scope, with_cost_avg=can_cost)
        value = selectors.stock_value(warehouse=warehouse, location=location) if can_cost else None
        paginator.stock_value = f"{value:.2f}" if value is not None else None

        payload = []
        for row in page:
            item: dict[str, Any] = {
                "part": row.part.pk,
                "article": row.part.article,
                "name": row.part.name,
                "unit": row.part.unit,
                "quantity": row.quantity,
                "available_quantity": row.available_quantity,
                "reserved_quantity": row.reserved_quantity,
                "issued_quantity": row.issued_quantity,
                "quarantine_quantity": row.quarantine_quantity,
                "min_stock": row.min_stock,
                "below_min": row.quantity < row.min_stock,
                "below_available_min": row.part.is_active
                and bool(row.available_shortage)
                and (owner is None or owner is selectors.OWNER_ANY),
                "available_deficit": (
                    row.available_shortage
                    if owner is None or owner is selectors.OWNER_ANY
                    else None
                ),
                "consignment_quantity": row.consignment_quantity,
                "unit_cost_avg": (
                    f"{row.unit_cost_avg:.2f}"
                    if can_cost and row.unit_cost_avg is not None
                    else None
                ),
            }
            payload.append(item)

        serializer = StockRowSerializer(payload, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        request=StockTransferSerializer,
        responses={201: StockTransferResponseSerializer},
    )
    @action(detail=False, methods=["post"], url_path="transfers")
    @replayable()
    def transfers(self, request: Request) -> Response:
        serializer = StockTransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        from_wh = get_object_or_404(Warehouse, pk=data["from_warehouse"])
        to_wh = get_object_or_404(Warehouse, pk=data["to_warehouse"])
        owner = None
        if data.get("owner") is not None:
            owner = get_object_or_404(Client, pk=data["owner"])

        document_ref = f"stock_transfer:{uuid.uuid4().hex[:12]}"
        allocations = data.get("allocations") or [
            {"lot": data["lot"], "quantity": data["quantity"]}
        ]
        lots = StockLot.objects.in_bulk(item["lot"] for item in allocations)
        if any(item["lot"] not in lots for item in allocations):
            raise Http404("Партия не найдена.")
        source = _optional_location(data, "from_location")
        target = _optional_location(data, "to_location")
        movements = stock_service.move_allocations(
            allocations=[(lots[item["lot"]], item["quantity"]) for item in allocations],
            from_warehouse=from_wh,
            to_warehouse=to_wh,
            from_location=source,
            to_location=target,
            owner=owner,
            document_ref=document_ref,
            user=request.user,
            comment=data.get("comment") or "",
        )
        payload = {
            "document_ref": document_ref,
            "movements": movements,
        }
        return Response(
            StockTransferResponseSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=StockWriteOffSerializer,
        responses={201: StockMovementSerializer},
    )
    @action(detail=False, methods=["post"], url_path="write-offs")
    @replayable()
    def write_offs(self, request: Request) -> Response:
        serializer = StockWriteOffSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lot = get_object_or_404(StockLot, pk=data["lot"])
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"])
        owner = None
        if data.get("owner") is not None:
            owner = get_object_or_404(Client, pk=data["owner"])

        document_ref = f"write_off:{uuid.uuid4().hex[:12]}"
        movement = stock_service.write_off(
            lot=lot,
            warehouse=warehouse,
            quantity=data["quantity"],
            reason=data["reason"],
            document_ref=document_ref,
            user=request.user,
            owner=owner,
            location=_optional_location(data),
            require_single_location=True,
        )
        return Response(
            StockMovementSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=StockWriteOffBatchSerializer,
        responses={201: StockTransferResponseSerializer},
    )
    @action(detail=False, methods=["post"], url_path="write-offs/batch")
    @replayable()
    def write_off_batch(self, request: Request) -> Response:
        serializer = StockWriteOffBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"])
        location = _optional_location(data)
        owner = get_object_or_404(Client, pk=data["owner"]) if data.get("owner") else None
        rows = data["allocations"]
        lots = StockLot.objects.in_bulk(row["lot"] for row in rows)
        if any(row["lot"] not in lots for row in rows):
            raise Http404("Партия не найдена.")
        ref = f"write_off:{uuid.uuid4().hex}"
        movements = stock_service.write_off_allocations(
            warehouse=warehouse,
            location=location,
            owner=owner,
            allocations=[(lots[row["lot"]], row["quantity"]) for row in rows],
            reason=data["reason"],
            document_ref=ref,
            user=request.user,
        )
        return Response(
            StockTransferResponseSerializer({"document_ref": ref, "movements": movements}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=StockOpeningSerializer,
        responses={201: StockOpeningResultSerializer},
    )
    @action(detail=False, methods=["post"], url_path="openings")
    @replayable()
    def openings(self, request: Request) -> Response:
        """Ввод уже имеющихся остатков без закупки и кассы."""
        serializer = StockOpeningSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        part = get_object_or_404(Part, pk=data["part"])
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"])

        document_ref = f"opening:{uuid.uuid4().hex[:12]}"
        lot, movement = stock_service.receive_opening(
            part=part,
            warehouse=warehouse,
            quantity=data["quantity"],
            unit_cost=data["unit_cost"],
            document_ref=document_ref,
            user=request.user,
            condition=data.get("condition") or "new",
            sale_price=data.get("sale_price"),
            note=data.get("note") or "",
            comment=data.get("comment") or "",
            location=_optional_location(data),
        )
        # BR-39: unit_cost не отдаём отдельным полем; партия видна в /lots/{id}/.
        payload = {
            "document_ref": document_ref,
            "lot_id": lot.pk,
            "lot_barcode": lot.barcode,
            "movement": movement,
        }
        return Response(
            StockOpeningResultSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema_view(
    list=extend_schema(responses={200: InventoryListSerializer}, tags=["inventories"]),
    retrieve=extend_schema(responses={200: InventorySerializer}, tags=["inventories"]),
    create=extend_schema(
        request=InventoryCreateSerializer,
        responses={201: InventorySerializer},
        tags=["inventories"],
    ),
)
class InventoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Inventory.objects.select_related("warehouse", "created_by").prefetch_related(
        "items__lot__part",
        "items__location",
        "items__owner",
    )
    serializer_class = InventorySerializer
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_class = InventoryFilter
    ordering_fields = ("date", "id", "created_at", "status")
    ordering = ("-date", "-id")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddInventory()]
        if self.action in ("lines", "apply"):
            if self.request.method in ("GET", "HEAD", "OPTIONS"):
                return [CanViewInventory()]
            return [CanChangeInventory()]
        return [CanViewInventory()]

    def get_serializer_class(self):
        if self.action == "list":
            return InventoryListSerializer
        return InventorySerializer

    @replayable()
    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = InventoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        warehouse = get_object_or_404(Warehouse, pk=data["warehouse"])
        inventory = inventory_service.create_draft(
            warehouse=warehouse,
            user=request.user,
            date_value=data.get("date"),
            comment=data.get("comment") or "",
        )
        # Слой 07: на складе клиента предзаполняем акт сверки учётными остатками.
        if warehouse.kind == WarehouseKind.CLIENT:
            inventory_service.seed_client_reconciliation(inventory=inventory)
            inventory = (
                Inventory.objects.select_related("warehouse", "created_by")
                .prefetch_related("items__lot__part", "items__owner")
                .get(pk=inventory.pk)
            )
        return Response(
            InventorySerializer(inventory).data,
            status=status.HTTP_201_CREATED,
        )

    def retrieve(self, request: Request, *args, **kwargs) -> Response:
        inventory = self.get_object()
        return Response(InventorySerializer(inventory).data)

    @extend_schema(
        methods=["GET"],
        responses={200: InventoryItemSerializer(many=True)},
        tags=["inventories"],
    )
    @extend_schema(
        methods=["PUT", "PATCH"],
        parameters=[OpenApiParameter("revision", str, required=False)],
        request=InventoryLineWriteSerializer(many=True),
        responses={200: InventoryItemSerializer(many=True)},
        tags=["inventories"],
    )
    @action(detail=True, methods=["get", "put", "patch"], url_path="lines")
    @replayable(access="get_object")
    def lines(self, request: Request, pk: str | None = None) -> Response:
        inventory = self.get_object()
        if request.method == "GET":
            items = inventory.items.select_related("lot__part", "owner", "location").all()
            page = self.paginate_queryset(items)
            ser = InventoryItemSerializer(page if page is not None else items, many=True)
            if page is not None:
                return self.get_paginated_response(ser.data)
            return Response(
                {"count": len(ser.data), "next": None, "previous": None, "results": ser.data}
            )

        raw = request.data
        if isinstance(raw, dict):
            lines_data = [raw]
        else:
            lines_data = raw
        write_ser = InventoryLineWriteSerializer(data=lines_data, many=True)
        write_ser.is_valid(raise_exception=True)

        with transaction.atomic():
            locked = inventory_service.lock_draft(inventory, self._revision(request))
            updated = self._set_lines(locked, write_ser.validated_data)
            items = locked.items.select_related(
                "lot__part", "owner", "location", "inventory"
            ).filter(pk__in=updated)
            return Response(InventoryItemSerializer(items, many=True).data)

    @staticmethod
    def _revision(request):
        value = request.query_params.get("revision")
        return drf_serializers.DateTimeField().run_validation(value) if value is not None else None

    @staticmethod
    def _set_lines(inventory, data):
        stock_service.lock_lots(line["lot"] for line in data)
        updated = []
        for line in data:
            lot = get_object_or_404(StockLot, pk=line["lot"])
            owner = None
            if line.get("owner") is not None:
                owner = get_object_or_404(Client, pk=line["owner"])
            item = inventory_service.set_item(
                inventory=inventory,
                lot=lot,
                actual_quantity=line["actual_quantity"],
                owner=owner,
                location=_optional_location(line),
                recount=line["recount"],
            )
            updated.append(item.pk)

        return updated

    @extend_schema(
        request=None,
        responses={200: InventoryApplyResponseSerializer},
        parameters=[OpenApiParameter("revision", str, required=False)],
        tags=["inventories"],
    )
    @action(detail=True, methods=["post"], url_path="apply")
    @replayable(access="get_object")
    def apply(self, request: Request, pk: str | None = None) -> Response:
        inventory = self.get_object()
        posted = inventory_service.apply(
            inventory=inventory, user=request.user, revision=self._revision(request)
        )
        movements = list(selectors.movement_history().filter(document_ref=f"inventory:{posted.pk}"))
        posted = (
            Inventory.objects.select_related("warehouse", "created_by")
            .prefetch_related("items__lot__part", "items__owner")
            .get(pk=posted.pk)
        )
        return Response(
            {
                "inventory": InventorySerializer(posted).data,
                "movements": StockMovementSerializer(movements, many=True).data,
            }
        )
