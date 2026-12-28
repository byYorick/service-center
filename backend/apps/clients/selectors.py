from __future__ import annotations

from django.db.models import Q, QuerySet

from apps.clients.models import Client, Device, Warehouse, WarehouseKind
from apps.common.phone import normalize_phone


def client_search(queryset, term):
    term = term.strip()
    if not term:
        return queryset
    match = (
        Q(name__icontains=term)
        | Q(inn__icontains=term)
        | Q(email__icontains=term)
        | Q(social__icontains=term)
    )
    if all(c.isdigit() or c in "+-() ." for c in term):
        phone = normalize_phone(term)
        if phone:
            match |= Q(phone__icontains=phone)
    return queryset.filter(match)


def client_matches(queryset, params):
    match = Q()
    for field in ("phone", "email", "inn", "name"):
        value = params.get("match_" + field, "").strip()
        if field == "phone":
            value = normalize_phone(value)
        if value:
            match |= Q(**{field + "__iexact": value})
    return queryset.filter(match) if match else queryset.none()


def search_clients(
    *,
    query: str = "",
    include_inactive: bool = False,
) -> QuerySet[Client]:
    """Поиск клиентов по части имени, телефона или ИНН."""
    qs = Client.objects.all()
    if not include_inactive:
        qs = qs.filter(is_active=True)

    return client_search(qs, query or "").order_by("name")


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
