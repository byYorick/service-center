from __future__ import annotations

from django.db import transaction

from apps.clients.models import Client, Device, Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation


def _validate_site(*, client: Client, site: Warehouse | None) -> None:
    if site is None:
        return
    if site.kind != WarehouseKind.CLIENT or site.client_id != client.pk:
        raise BusinessRuleViolation(
            "Объект эксплуатации должен принадлежать тому же клиенту",
            code="device_site_mismatch",
            rule="",
            fields={"site": ["Выберите склад этого клиента"]},
        )


@transaction.atomic
def create_device(
    *,
    client: Client,
    kind: str,
    brand: str = "",
    model: str = "",
    serial_number: str = "",
    site: Warehouse | None = None,
    note: str = "",
    is_active: bool = True,
) -> Device:
    _validate_site(client=client, site=site)
    return Device.objects.create(
        client=client,
        site=site,
        kind=kind.strip(),
        brand=brand.strip(),
        model=model.strip(),
        serial_number=serial_number.strip(),
        note=note,
        is_active=is_active,
    )


@transaction.atomic
def update_device(
    *,
    device: Device,
    kind: str | None = None,
    brand: str | None = None,
    model: str | None = None,
    serial_number: str | None = None,
    site: Warehouse | None = None,
    set_site: bool = False,
    note: str | None = None,
    is_active: bool | None = None,
) -> Device:
    if set_site:
        _validate_site(client=device.client, site=site)
        device.site = site
    if kind is not None:
        device.kind = kind.strip()
    if brand is not None:
        device.brand = brand.strip()
    if model is not None:
        device.model = model.strip()
    if serial_number is not None:
        device.serial_number = serial_number.strip()
    if note is not None:
        device.note = note
    if is_active is not None:
        device.is_active = is_active
    device.save()
    return device


@transaction.atomic
def deactivate_device(*, device: Device) -> Device:
    device.is_active = False
    device.save(update_fields=["is_active", "updated_at"])
    return device
