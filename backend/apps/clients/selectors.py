from __future__ import annotations

from django.db.models import Q, QuerySet

from apps.clients.models import Client, Device, Warehouse, WarehouseKind


def search_clients(
    *,
    query: str = "",
    include_inactive: bool = False,
) -> QuerySet[Client]:
    """Поиск клиентов по части имени, телефона или ИНН."""
    qs = Client.objects.all()
    if not include_inactive:
        qs = qs.filter(is_active=True)

    term = (query or "").strip()
    if term:
        # icontains → ILIKE в PostgreSQL (кириллица без учёта регистра).
        qs = qs.filter(
            Q(name__icontains=term) | Q(phone__icontains=term) | Q(inn__icontains=term),
        )
    return qs.order_by("name")


def client_devices(
    *,
    client: Client,
    include_inactive: bool = False,
) -> QuerySet[Device]:
    """Список оборудования клиента."""
    qs = Device.objects.filter(client=client).select_related("site")
    if not include_inactive:
        qs = qs.filter(is_active=True)
    return qs.order_by("brand", "model", "serial_number")


def client_warehouses(
    *,
    client: Client,
    include_inactive: bool = False,
) -> QuerySet[Warehouse]:
    """Склады клиента (kind=client)."""
    qs = Warehouse.objects.filter(client=client, kind=WarehouseKind.CLIENT)
    if not include_inactive:
        qs = qs.filter(is_active=True)
    return qs.order_by("name")


def list_service_warehouses(*, include_inactive: bool = False) -> QuerySet[Warehouse]:
    qs = Warehouse.objects.exclude(kind=WarehouseKind.CLIENT)
    if not include_inactive:
        qs = qs.filter(is_active=True)
    return qs.order_by("kind")


def service_main_warehouse() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.SERVICE_MAIN)


def consignment_zone() -> Warehouse:
    return Warehouse.objects.get(kind=WarehouseKind.CONSIGNMENT_ZONE)
