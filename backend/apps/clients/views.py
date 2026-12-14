from __future__ import annotations

import django_filters
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import mixins, status, viewsets
from rest_framework.request import Request
from rest_framework.response import Response

from apps.clients.models import Client, Device, Warehouse, WarehouseKind
from apps.clients.permissions import (
    CanAddClient,
    CanAddClientWarehouse,
    CanAddDevice,
    CanDeactivateClient,
    CanDeactivateDevice,
    CanDeactivateWarehouse,
    CanEditClient,
    CanEditClientWarehouse,
    CanEditDevice,
    CanEditServiceWarehouse,
    CanViewClient,
    CanViewDevice,
    CanViewWarehouse,
)
from apps.clients.serializers import (
    ClientSerializer,
    ClientUpdateSerializer,
    ClientWarehouseUpdateSerializer,
    ClientWarehouseWriteSerializer,
    ClientWriteSerializer,
    DeviceSerializer,
    DeviceUpdateSerializer,
    DeviceWriteSerializer,
    ServiceWarehouseUpdateSerializer,
    WarehouseSerializer,
)
from apps.clients.services import clients as clients_service
from apps.clients.services import devices as devices_service
from apps.clients.services import warehouses as warehouses_service
from apps.common.catalog import apply_catalog_active_filter, hard_or_soft_delete


class ClientFilter(django_filters.FilterSet):
    kind = django_filters.CharFilter()
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = Client
        fields = ("kind", "is_active")


class WarehouseFilter(django_filters.FilterSet):
    kind = django_filters.CharFilter()
    client = django_filters.NumberFilter(field_name="client_id")
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = Warehouse
        fields = ("kind", "client", "is_active")


class DeviceFilter(django_filters.FilterSet):
    client = django_filters.NumberFilter(field_name="client_id")
    site = django_filters.NumberFilter(field_name="site_id")
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = Device
        fields = ("client", "site", "is_active")


@extend_schema_view(
    list=extend_schema(responses={200: ClientSerializer}, tags=["clients"]),
    retrieve=extend_schema(responses={200: ClientSerializer}, tags=["clients"]),
    create=extend_schema(
        request=ClientWriteSerializer,
        responses={201: ClientSerializer},
        tags=["clients"],
    ),
    partial_update=extend_schema(
        request=ClientUpdateSerializer,
        responses={200: ClientSerializer},
        tags=["clients"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["clients"]),
)
class ClientViewSet(viewsets.ModelViewSet):
    queryset = Client.objects.all()
    serializer_class = ClientSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = ClientFilter
    search_fields = ("name", "phone", "inn")
    ordering_fields = ("name", "created_at", "phone")
    ordering = ("name",)

    def get_permissions(self):
        if self.action == "create":
            return [CanAddClient()]
        if self.action in ("partial_update", "update"):
            return [CanEditClient()]
        if self.action == "destroy":
            return [CanDeactivateClient()]
        return [CanViewClient()]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = ClientWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        client = clients_service.create_client(**serializer.validated_data)
        return Response(ClientSerializer(client).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        client = self.get_object()
        serializer = ClientUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = clients_service.update_client(client=client, **serializer.validated_data)
        return Response(ClientSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        client = self.get_object()
        hard_or_soft_delete(
            instance=client,
            request=request,
            deactivate=lambda obj: clients_service.deactivate_client(client=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    list=extend_schema(responses={200: WarehouseSerializer}, tags=["client-warehouses"]),
    create=extend_schema(
        request=ClientWarehouseWriteSerializer,
        responses={201: WarehouseSerializer},
        tags=["client-warehouses"],
    ),
    partial_update=extend_schema(
        request=ClientWarehouseUpdateSerializer,
        responses={200: WarehouseSerializer},
        tags=["client-warehouses"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["client-warehouses"]),
)
class ClientWarehouseViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = WarehouseSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = WarehouseFilter
    search_fields = ("name", "code")
    ordering_fields = ("name", "code", "created_at")
    ordering = ("name",)

    def get_permissions(self):
        if self.action == "create":
            return [CanAddClientWarehouse()]
        if self.action in ("partial_update", "update"):
            return [CanEditClientWarehouse()]
        if self.action == "destroy":
            return [CanDeactivateWarehouse()]
        return [CanViewWarehouse()]

    def get_client(self) -> Client:
        return get_object_or_404(Client, pk=self.kwargs["client_pk"])

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Warehouse.objects.none()
        return Warehouse.objects.filter(
            client_id=self.kwargs["client_pk"],
            kind=WarehouseKind.CLIENT,
        )

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def create(self, request: Request, *args, **kwargs) -> Response:
        client = self.get_client()
        serializer = ClientWarehouseWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        warehouse = warehouses_service.create_warehouse(
            kind=WarehouseKind.CLIENT,
            client=client,
            **serializer.validated_data,
        )
        return Response(WarehouseSerializer(warehouse).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        warehouse = self.get_object()
        serializer = ClientWarehouseUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = warehouses_service.update_warehouse(
            warehouse=warehouse,
            **serializer.validated_data,
        )
        return Response(WarehouseSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        warehouse = self.get_object()
        hard_or_soft_delete(
            instance=warehouse,
            request=request,
            deactivate=lambda obj: warehouses_service.deactivate_warehouse(warehouse=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    list=extend_schema(responses={200: DeviceSerializer}, tags=["client-devices"]),
    create=extend_schema(
        request=DeviceWriteSerializer,
        responses={201: DeviceSerializer},
        tags=["client-devices"],
    ),
    partial_update=extend_schema(
        request=DeviceUpdateSerializer,
        responses={200: DeviceSerializer},
        tags=["client-devices"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["client-devices"]),
)
class ClientDeviceViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = DeviceSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = DeviceFilter
    search_fields = (
        "brand",
        "model",
        "serial_number",
        "kind",
        "equipment_model__name",
        "equipment_revision__code",
    )
    ordering_fields = ("brand", "model", "serial_number", "created_at")
    ordering = ("brand", "model", "serial_number")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddDevice()]
        if self.action in ("partial_update", "update"):
            return [CanEditDevice()]
        if self.action == "destroy":
            return [CanDeactivateDevice()]
        return [CanViewDevice()]

    def get_client(self) -> Client:
        return get_object_or_404(Client, pk=self.kwargs["client_pk"])

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Device.objects.none()
        return Device.objects.filter(client_id=self.kwargs["client_pk"]).select_related(
            "client",
            "site",
            "equipment_model",
            "equipment_revision",
        )

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def _resolve_site(self, site_id: int | None) -> Warehouse | None:
        if site_id is None:
            return None
        return get_object_or_404(Warehouse, pk=site_id)

    def create(self, request: Request, *args, **kwargs) -> Response:
        client = self.get_client()
        serializer = DeviceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        site_id = data.pop("site_id", None)
        site = self._resolve_site(site_id)
        device = devices_service.create_device(client=client, site=site, **data)
        return Response(
            DeviceSerializer(device).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        device = self.get_object()
        serializer = DeviceUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        set_site = "site_id" in data
        site = None
        if set_site:
            site_id = data.pop("site_id")
            site = self._resolve_site(site_id)
        updated = devices_service.update_device(
            device=device,
            site=site,
            set_site=set_site,
            **data,
        )
        return Response(DeviceSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        device = self.get_object()
        hard_or_soft_delete(
            instance=device,
            request=request,
            deactivate=lambda obj: devices_service.deactivate_device(device=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    list=extend_schema(responses={200: DeviceSerializer}, tags=["devices"]),
    retrieve=extend_schema(responses={200: DeviceSerializer}, tags=["devices"]),
    partial_update=extend_schema(
        request=DeviceUpdateSerializer,
        responses={200: DeviceSerializer},
        tags=["devices"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["devices"]),
)
class DeviceViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Device.objects.select_related(
        "client", "site", "equipment_model", "equipment_revision"
    )
    serializer_class = DeviceSerializer
    http_method_names = ["get", "patch", "delete", "head", "options"]
    filterset_class = DeviceFilter
    search_fields = (
        "kind",
        "brand",
        "model",
        "serial_number",
        "equipment_model__name",
        "equipment_revision__code",
    )
    ordering_fields = ("brand", "model", "serial_number", "created_at")
    ordering = ("brand", "model", "serial_number")

    def get_permissions(self):
        if self.action in ("partial_update", "update"):
            return [CanEditDevice()]
        if self.action == "destroy":
            return [CanDeactivateDevice()]
        return [CanViewDevice()]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        device = self.get_object()
        serializer = DeviceUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        set_site = "site_id" in data
        site = None
        if set_site:
            site_id = data.pop("site_id")
            site = get_object_or_404(Warehouse, pk=site_id) if site_id is not None else None
        updated = devices_service.update_device(
            device=device,
            site=site,
            set_site=set_site,
            **data,
        )
        return Response(DeviceSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        device = self.get_object()
        hard_or_soft_delete(
            instance=device,
            request=request,
            deactivate=lambda obj: devices_service.deactivate_device(device=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema_view(
    list=extend_schema(responses={200: WarehouseSerializer}, tags=["warehouses"]),
    retrieve=extend_schema(responses={200: WarehouseSerializer}, tags=["warehouses"]),
    partial_update=extend_schema(
        request=ServiceWarehouseUpdateSerializer,
        responses={200: WarehouseSerializer},
        tags=["warehouses"],
    ),
)
class WarehouseViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Список складов (в т.ч. сервиса). Создание складов сервиса через API запрещено."""

    queryset = Warehouse.objects.select_related("client").all()
    serializer_class = WarehouseSerializer
    http_method_names = ["get", "patch", "head", "options"]
    filterset_class = WarehouseFilter
    search_fields = ("name", "code", "address")
    ordering_fields = ("kind", "name", "created_at")
    ordering = ("kind", "name")
    permission_classes = [CanEditServiceWarehouse]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        warehouse = self.get_object()
        if warehouse.kind == WarehouseKind.CLIENT:
            # Клиентские склады правятся через nested API.
            return Response(
                {
                    "detail": "Клиентский склад изменяйте через /clients/{id}/warehouses/",
                    "code": "use_nested_warehouse_api",
                    "rule": "",
                    "fields": {},
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = ServiceWarehouseUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = warehouses_service.update_warehouse(
            warehouse=warehouse,
            **serializer.validated_data,
        )
        return Response(WarehouseSerializer(updated).data)
