from __future__ import annotations

import django_filters
from django.db.models import CharField, Prefetch, Q, Sum, Value
from django.db.models.functions import Cast, Concat
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.idempotency import replayable
from apps.common.pagination import StandardPagination
from apps.orders.models import RepairPartRequirement
from apps.orders.selectors import orders_visible_to
from apps.orders.services.requirements import ACTIVE_STATUSES
from apps.trade.models import (
    PurchaseItem,
    PurchaseRequest,
    PurchaseRequestItem,
    PurchaseRequestStatus,
    SupplierOffer,
)
from apps.trade.permissions import CanAddPurchase, CanChangePurchase, CanViewProcurement
from apps.trade.serializers import PurchaseDetailSerializer
from apps.trade.services import supply
from apps.trade.services.offers import save_offer
from apps.trade.supply_selectors import (
    compare_offers,
    deficit_rows,
    remaining_needs,
    with_receipt_totals,
)
from apps.trade.supply_serializers import (
    DeficitSerializer,
    OfferComparisonQuerySerializer,
    OfferComparisonSerializer,
    ProcurementNeedSerializer,
    PurchaseRequestCancelSerializer,
    PurchaseRequestSerializer,
    PurchaseRequestWriteSerializer,
    ReceiptCreateSerializer,
    RequestConfirmSerializer,
    RequestRevisionSerializer,
    SupplierOfferSerializer,
)
from apps.warehouse.models import Part
from apps.warehouse.services.stock import positive_quantity


class OfferFilter(django_filters.FilterSet):
    part = django_filters.NumberFilter(field_name="part_id")
    supplier = django_filters.NumberFilter(field_name="supplier_id")

    class Meta:
        model = SupplierOffer
        fields = ("part", "supplier", "currency")


@extend_schema_view(
    list=extend_schema(tags=["procurement"]), retrieve=extend_schema(tags=["procurement"])
)
class SupplierOfferViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    queryset = SupplierOffer.objects.select_related("supplier", "part")
    serializer_class = SupplierOfferSerializer
    filterset_class = OfferFilter
    search_fields = (
        "vendor_sku",
        "part__article",
        "part__name",
        "supplier__name",
        "part__mpn",
        "part__markings__text",
    )

    def get_permissions(self):
        if self.action in {"create", "partial_update"}:
            return [CanViewProcurement(), CanChangePurchase()]
        return [CanViewProcurement()]

    @extend_schema(
        request=SupplierOfferSerializer,
        responses={201: SupplierOfferSerializer},
        tags=["procurement"],
    )
    @replayable()
    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        record = save_offer(data=serializer.validated_data)
        return Response(self.get_serializer(record).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        request=SupplierOfferSerializer, responses=SupplierOfferSerializer, tags=["procurement"]
    )
    def partial_update(self, request, pk=None):
        offer = self.get_object()
        serializer = self.get_serializer(offer, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        return Response(
            self.get_serializer(save_offer(data=serializer.validated_data, offer_id=offer.pk)).data
        )

    @extend_schema(
        parameters=[OfferComparisonQuerySerializer],
        responses=OfferComparisonSerializer(many=True),
        tags=["procurement"],
    )
    @action(detail=False, methods=["get"])
    def compare(self, request):
        serializer = OfferComparisonQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        part = get_object_or_404(Part, pk=data["part"])
        result = compare_offers(part_id=part.pk, quantity=positive_quantity(data["quantity"]))
        return Response(OfferComparisonSerializer(result, many=True).data)


class RequestFilter(django_filters.FilterSet):
    order = django_filters.NumberFilter(field_name="items__requirement__order_id", distinct=True)
    supplier = django_filters.NumberFilter(field_name="supplier_id")

    class Meta:
        model = PurchaseRequest
        fields = ("id", "supplier", "status", "expected_on")


def _request_queryset():
    receipts = PurchaseItem.objects.select_related("purchase").annotate(
        reserved=Sum(
            "lot__reservations__reserved",
            filter=Q(
                lot__reservations__document_ref=Concat(
                    Value("repairpartrequirement:"),
                    Cast("request_item__requirement_id", CharField()),
                )
            ),
            default=0,
        )
    )
    items = with_receipt_totals(
        PurchaseRequestItem.objects.select_related("part", "requirement__order")
    ).prefetch_related(Prefetch("receipt_items", queryset=receipts))
    return PurchaseRequest.objects.select_related("supplier").prefetch_related(
        Prefetch("items", queryset=items, to_attr="received_items"),
    )


def _attach_request_flags(obj):
    obj.fully_received = all(row.received == row.quantity for row in obj.received_items)
    obj.overdue = (
        not obj.fully_received
        and obj.status == PurchaseRequestStatus.CONFIRMED
        and obj.expected_on < timezone.localdate()
    )
    return obj


@extend_schema_view(
    list=extend_schema(tags=["procurement"]), retrieve=extend_schema(tags=["procurement"])
)
class PurchaseRequestViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    queryset = PurchaseRequest.objects.all()
    search_fields = (
        "=id",
        "supplier__name",
        "items__part__article",
        "items__part__name",
        "items__requirement__order__number",
        "items__offer__vendor_sku",
    )
    filterset_class = RequestFilter
    serializer_class = PurchaseRequestSerializer

    def get_queryset(self):
        return _request_queryset()

    def get_permissions(self):
        if self.action in {"create", "receipts"}:
            return [CanViewProcurement(), CanAddPurchase()]
        if self.action in {"confirm", "cancel", "revise"}:
            return [CanViewProcurement(), CanChangePurchase()]
        return [CanViewProcurement()]

    def list(self, request, *args, **kwargs):
        rows = self.paginate_queryset(self.filter_queryset(self.get_queryset()))
        return self.get_paginated_response(
            self.get_serializer([_attach_request_flags(row) for row in rows], many=True).data
        )

    @extend_schema(responses=DeficitSerializer(many=True))
    @action(detail=True, methods=["get"], filter_backends=[], pagination_class=None)
    def forecast(self, request, pk=None):
        parts = Part.objects.filter(pk__in=self.get_object().items.values("part_id"))
        return Response(DeficitSerializer(deficit_rows(list(parts)), many=True).data)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.get_serializer(_attach_request_flags(self.get_object())).data)

    def _render(self, obj, code=200):
        return Response(
            self.get_serializer(_attach_request_flags(_request_queryset().get(pk=obj.pk))).data,
            status=code,
        )

    @extend_schema(
        request=PurchaseRequestWriteSerializer,
        responses={201: PurchaseRequestSerializer},
        tags=["procurement"],
    )
    @replayable()
    def create(self, request):
        data = self._validated_lines(request, PurchaseRequestWriteSerializer)
        return self._render(
            supply.create_request(user=request.user, **data), status.HTTP_201_CREATED
        )

    @extend_schema(
        request=RequestRevisionSerializer, responses=PurchaseRequestSerializer, tags=["procurement"]
    )
    @action(detail=True, methods=["post"])
    @replayable(access="get_object")
    def revise(self, request, pk=None):
        data = self._validated_lines(request, RequestRevisionSerializer)
        return self._render(supply.revise_request(request=self.get_object(), **data))

    def _validated_lines(self, request, schema):
        serializer = schema(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        ids = {row["requirement"] for row in data["items"] if row.get("requirement")}
        needs = RepairPartRequirement.objects.filter(
            order__in=orders_visible_to(user=request.user)
        ).in_bulk(ids)
        if ids - needs.keys():
            raise Http404
        for row in data["items"]:
            if row.get("requirement"):
                row["requirement"] = needs[row["requirement"]]
        return data

    @extend_schema(
        request=RequestConfirmSerializer, responses=PurchaseRequestSerializer, tags=["procurement"]
    )
    @action(detail=True, methods=["post"])
    @replayable(access="get_object")
    def confirm(self, request, pk=None):
        serializer = RequestConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._render(supply.confirm_request(self.get_object(), **serializer.validated_data))

    @extend_schema(
        request=PurchaseRequestCancelSerializer,
        responses=PurchaseRequestSerializer,
        tags=["procurement"],
    )
    @action(detail=True, methods=["post"])
    @replayable(access="get_object")
    def cancel(self, request, pk=None):
        serializer = PurchaseRequestCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return self._render(
            supply.cancel_request(self.get_object(), serializer.validated_data["reason"])
        )

    @extend_schema(
        request=ReceiptCreateSerializer,
        responses={201: PurchaseDetailSerializer},
        tags=["procurement"],
    )
    @action(detail=True, methods=["post"])
    @replayable(access="get_object")
    def receipts(self, request, pk=None):
        serializer = ReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        items = data.pop("items")
        result = supply.create_receipt(
            request=self.get_object(),
            rows=items,
            user=request.user,
            **data,
        )
        return Response(
            PurchaseDetailSerializer(result, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class DeficitView(APIView):
    permission_classes = [CanViewProcurement]

    @extend_schema(
        parameters=[
            OpenApiParameter("search", str),
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
        ],
        responses=DeficitSerializer(many=True),
        tags=["procurement"],
    )
    def get(self, request):
        query = Part.objects.filter(is_active=True)
        term = request.query_params.get("search", "").strip()
        if term:
            query = query.filter(
                Q(article__icontains=term)
                | Q(name__icontains=term)
                | Q(sku__iexact=term)
                | Q(mpn__icontains=term)
                | Q(markings__text__icontains=term)
                | Q(vendor_codes__vendor_sku__icontains=term)
                | Q(supplier_offers__vendor_sku__icontains=term)
            ).distinct()
        focus = request.query_params.get("focus")

        def include(row):
            if focus == "ordered":
                return bool(row["arrivals"])
            if focus == "late":
                return any(a["late"] for a in row["arrivals"])
            if focus == "today":
                return row["deadline"] == timezone.localdate()
            relevant = row["suggested"] > 0 or row["deadline_shortage"] > 0
            return relevant and (focus != "unpriced" or not row["priced"])

        results = [row for row in deficit_rows(list(query)) if include(row)]
        results.sort(
            key=lambda row: (
                -row["urgent_shortage"],
                -row["repair_shortage"],
                -row["suggested"],
                row["article"],
            )
        )
        paginator = StandardPagination()
        page = paginator.paginate_queryset(results, request, view=self)
        return paginator.get_paginated_response(DeficitSerializer(page, many=True).data)


class ProcurementNeedsView(APIView):
    permission_classes = [CanViewProcurement, CanAddPurchase]

    @extend_schema(
        parameters=[OpenApiParameter("part", int)],
        responses=ProcurementNeedSerializer(many=True),
        tags=["procurement"],
    )
    def get(self, request):
        filter_query = OfferComparisonQuerySerializer(
            data={"part": request.query_params.get("part"), "quantity": "1"}
        )
        filter_query.is_valid(raise_exception=True)
        rows = list(
            RepairPartRequirement.objects.filter(
                part_id=filter_query.validated_data["part"],
                order__status__in=ACTIVE_STATUSES,
                cancelled_at__isnull=True,
                order__in=orders_visible_to(user=request.user),
            ).select_related("order")
        )
        return Response(ProcurementNeedSerializer(remaining_needs(rows), many=True).data)
