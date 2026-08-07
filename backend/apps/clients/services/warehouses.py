from __future__ import annotations

from django.db import transaction

from apps.clients.models import Client, Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.printing.services import barcode as barcode_service


def _validate_client_link(*, kind: str, client: Client | None) -> None:
    if kind == WarehouseKind.CLIENT:
        if client is None:
            raise BusinessRuleViolation(
                "Склад клиента обязан быть привязан к клиенту",
                code="warehouse_client_required",
                rule="",
                fields={"client": ["Укажите клиента"]},
            )
    elif client is not None:
        raise BusinessRuleViolation(
            "У склада сервиса не может быть клиента",
            code="warehouse_client_forbidden",
            rule="",
            fields={"client": ["Для склада сервиса клиент не задаётся"]},
        )


@transaction.atomic
def create_warehouse(
    *,
    kind: str,
    name: str,
    client: Client | None = None,
    code: str = "",
    address: str = "",
    is_active: bool = True,
) -> Warehouse:
    _validate_client_link(kind=kind, client=client)
    warehouse = Warehouse.objects.create(
        kind=kind,
        client=client,
        name=name.strip(),
        code=code.strip(),
        address=address.strip(),
        is_active=is_active,
    )
    barcode_service.assign_if_empty(warehouse)
    return warehouse


@transaction.atomic
def update_warehouse(
    *,
    warehouse: Warehouse,
    name: str | None = None,
    code: str | None = None,
    address: str | None = None,
    is_active: bool | None = None,
    client: Client | None = None,
    set_client: bool = False,
) -> Warehouse:
    """
    Склады сервиса не меняют kind и client.
    Для клиентского склада можно сменить client через set_client=True.
    """
    if warehouse.kind != WarehouseKind.CLIENT and set_client:
        raise BusinessRuleViolation(
            "Нельзя привязать клиента к складу сервиса",
            code="warehouse_client_forbidden",
            rule="",
            fields={"client": ["Для склада сервиса клиент не задаётся"]},
        )

    if set_client:
        _validate_client_link(kind=warehouse.kind, client=client)
        warehouse.client = client

    if name is not None:
        warehouse.name = name.strip()
    if code is not None:
        warehouse.code = code.strip()
    if address is not None:
        warehouse.address = address.strip()
    if is_active is not None:
        warehouse.is_active = is_active
    warehouse.save()
    return warehouse


@transaction.atomic
def deactivate_warehouse(*, warehouse: Warehouse) -> Warehouse:
    warehouse.is_active = False
    warehouse.save(update_fields=["is_active", "updated_at"])
    return warehouse
