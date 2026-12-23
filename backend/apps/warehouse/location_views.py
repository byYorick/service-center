from __future__ import annotations

from uuid import uuid4

import django_filters
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Client, Warehouse
from apps.common.idempotency import replayable
from apps.warehouse.location_selectors import location_contents, lot_location_availability
from apps.warehouse.location_serializers import (
    LocationContentsSerializer,
    LotLocationSerializer,
    QuarantineReleaseSerializer,
    StorageLocationRenameSerializer,
    StorageLocationSerializer,
    StorageLocationWriteSerializer,
)
from apps.warehouse.models import StockLot, StorageLocation
from apps.warehouse.permissions import CanOperateStock, CanViewStockLot
from apps.warehouse.serializers import StockTransferResponseSerializer
from apps.warehouse.services import stock, storage_locations


class StorageLocationFilter(django_filters.FilterSet):
    warehouse = django_filters.NumberFilter(field_name="warehouse_id")

    class Meta:
        model = StorageLocation
        fields = ("warehouse", "kind")


@extend_schema_view(
    list=extend_schema(tags=["storage-locations"]),
    retrieve=extend_schema(tags=["storage-locations"]),
)
class StorageLocationViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet
):
    queryset = StorageLocation.objects.select_related("warehouse", "parent")
    filterset_class = StorageLocationFilter
    search_fields = ("code", "name", "barcode", "parent__code")
    serializer_class = StorageLocationSerializer

    def get_permissions(self):
        if self.action in ("create", "partial_update"):
            return [CanViewStockLot(), CanOperateStock()]
        return [CanViewStockLot()]

    @extend_schema(
        request=StorageLocationWriteSerializer,
        responses={201: StorageLocationSerializer},
        tags=["storage-locations"],
    )
    @replayable()
    def create(self, request):
        serializer = StorageLocationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        warehouse = get_object_or_404(Warehouse, pk=data.pop("warehouse"), is_active=True)
        parent_id = data.pop("parent", None)
        parent = get_object_or_404(StorageLocation, pk=parent_id) if parent_id else None
        location = storage_locations.create_location(warehouse=warehouse, parent=parent, **data)
        return Response(StorageLocationSerializer(location).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        request=StorageLocationRenameSerializer,
        responses={200: StorageLocationSerializer},
        tags=["storage-locations"],
    )
    def partial_update(self, request, pk=None):
        serializer = StorageLocationRenameSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        location = storage_locations.rename_location(
            self.get_object(), serializer.validated_data["name"]
        )
        return Response(StorageLocationSerializer(location).data)

    @extend_schema(
        responses={200: LocationContentsSerializer(many=True)}, tags=["storage-locations"]
    )
    @action(detail=True, methods=["get"])
    def contents(self, request, pk=None):
        rows = self.paginate_queryset(location_contents(self.get_object()))
        return self.get_paginated_response(LocationContentsSerializer(rows, many=True).data)


class LotLocationsView(APIView):
    permission_classes = [CanViewStockLot]

    @extend_schema(responses={200: LotLocationSerializer(many=True)}, tags=["storage-locations"])
    def get(self, request, lot_id):
        lot = get_object_or_404(StockLot, pk=lot_id)
        return Response(LotLocationSerializer(lot_location_availability(lot), many=True).data)


class QuarantineReleaseView(APIView):
    permission_classes = [CanViewStockLot, CanOperateStock]

    @extend_schema(
        request=QuarantineReleaseSerializer,
        responses={201: StockTransferResponseSerializer},
        tags=["storage-locations"],
    )
    @replayable()
    def post(self, request):
        serializer = QuarantineReleaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        ref = f"quarantine_release:{uuid4().hex}"
        owner = get_object_or_404(Client, pk=data["owner"]) if data.get("owner") else None
        movements = stock.release_quarantine(
            lot=get_object_or_404(StockLot, pk=data["lot"]),
            location=get_object_or_404(StorageLocation, pk=data["from_location"]),
            target=get_object_or_404(StorageLocation, pk=data["to_location"]),
            owner=owner,
            quantity=data["quantity"],
            comment=data["comment"],
            user=request.user,
            document_ref=ref,
        )
        result = {"document_ref": ref, "movements": movements}
        return Response(
            StockTransferResponseSerializer(result).data, status=status.HTTP_201_CREATED
        )
