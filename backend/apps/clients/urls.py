from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.clients.views import (
    ClientDeviceViewSet,
    ClientViewSet,
    ClientWarehouseViewSet,
    DeviceViewSet,
    WarehouseViewSet,
)

router = DefaultRouter()
router.register("clients", ClientViewSet, basename="client")
router.register("devices", DeviceViewSet, basename="device")
router.register("warehouses", WarehouseViewSet, basename="warehouse")

client_warehouse_list = ClientWarehouseViewSet.as_view({"get": "list", "post": "create"})
client_warehouse_detail = ClientWarehouseViewSet.as_view(
    {"patch": "partial_update", "delete": "destroy"},
)
client_device_list = ClientDeviceViewSet.as_view({"get": "list", "post": "create"})
client_device_detail = ClientDeviceViewSet.as_view(
    {"patch": "partial_update", "delete": "destroy"},
)

urlpatterns = [
    path(
        "clients/<int:client_pk>/warehouses/",
        client_warehouse_list,
        name="client-warehouse-list",
    ),
    path(
        "clients/<int:client_pk>/warehouses/<int:pk>/",
        client_warehouse_detail,
        name="client-warehouse-detail",
    ),
    path(
        "clients/<int:client_pk>/devices/",
        client_device_list,
        name="client-device-list",
    ),
    path(
        "clients/<int:client_pk>/devices/<int:pk>/",
        client_device_detail,
        name="client-device-detail",
    ),
    path("", include(router.urls)),
]
