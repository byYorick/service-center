from __future__ import annotations

from django.db import IntegrityError, transaction

from apps.clients.models import Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.printing.services import barcode
from apps.warehouse.models import StorageLocation
from apps.warehouse.models import StorageLocationKind as Kind

SYSTEM_LOCATIONS = {
    Kind.UNPLACED: ("UNPLACED", "Без размещения"),
    Kind.QUARANTINE: ("QUARANTINE", "Карантин"),
}
PARENTS = {
    Kind.CABINET: {None},
    Kind.SHELF: {None, Kind.CABINET},
    Kind.BIN: {None, Kind.CABINET, Kind.SHELF},
    Kind.CELL: {None, Kind.CABINET, Kind.SHELF, Kind.BIN},
}
STORAGE_KINDS = {Kind.CELL, Kind.REPAIR, *SYSTEM_LOCATIONS}


def invalid_location(detail: str, field: str = "location") -> BusinessRuleViolation:
    return BusinessRuleViolation(
        detail,
        code="invalid_storage_location",
        rule="D01",
        fields={field: [detail]},
    )


@transaction.atomic
def system_location(warehouse: Warehouse, kind: Kind = Kind.UNPLACED) -> StorageLocation:
    code, name = SYSTEM_LOCATIONS[kind]
    result, created = StorageLocation.objects.get_or_create(
        warehouse=warehouse,
        kind=kind,
        defaults={"code": code, "name": name},
    )
    if created:
        barcode.assign_if_empty(result)
    return result


@transaction.atomic
def create_location(
    *,
    warehouse: Warehouse,
    code: str,
    name: str,
    kind: str,
    parent: StorageLocation | None,
) -> StorageLocation:
    parent_kind = parent.kind if parent else None
    if kind not in PARENTS or parent_kind not in PARENTS[kind]:
        raise invalid_location("Недопустимая вложенность места хранения.", "parent")
    if parent and parent.warehouse_id != warehouse.pk:
        raise invalid_location("Родительский адрес находится на другом складе.", "parent")
    code = code.strip().upper()
    if code in {value[0] for value in SYSTEM_LOCATIONS.values()}:
        raise invalid_location("Этот код зарезервирован для системного адреса.", "code")
    try:
        with transaction.atomic():
            result = StorageLocation.objects.create(
                warehouse=warehouse,
                code=code,
                name=name.strip(),
                kind=kind,
                parent=parent,
            )
    except IntegrityError as exc:
        if StorageLocation.objects.filter(code=code).exists():
            raise invalid_location("Код места хранения уже используется.", "code") from exc
        raise
    barcode.assign_if_empty(result)
    for system_kind in SYSTEM_LOCATIONS:
        system_location(warehouse, system_kind)
    return result


def validate_location(
    warehouse: Warehouse,
    location: StorageLocation,
    *,
    field: str = "location",
) -> None:
    if location.warehouse_id != warehouse.pk:
        raise invalid_location("Адрес относится к другому складу.", field)
    if location.kind not in STORAGE_KINDS:
        raise invalid_location("Для движения укажите ячейку или системную зону.", field)


def ensure_released_location(location: StorageLocation) -> None:
    if location.kind == Kind.QUARANTINE:
        raise BusinessRuleViolation(
            "Деталь в карантине. Сначала подтвердите допуск на складе.",
            code="stock_in_quarantine",
            rule="D11",
            fields={"location": ["Требуется допуск"]},
        )


def rename_location(location: StorageLocation, name: str) -> StorageLocation:
    if location.kind in SYSTEM_LOCATIONS or location.kind == Kind.REPAIR:
        raise invalid_location("Системный адрес нельзя переименовать.", "name")
    location.name = name.strip()
    location.save(update_fields=["name", "updated_at"])
    return location


def ensure_regular_location(location: StorageLocation) -> None:
    if location.kind == Kind.REPAIR:
        raise invalid_location("Используйте операции выдачи и возврата в заказ-наряде.")


@transaction.atomic
def repair_location(warehouse: Warehouse, *, reference: str, label: str) -> StorageLocation:
    code = f"REPAIR:{warehouse.pk}:{reference}"
    result, created = StorageLocation.objects.get_or_create(
        warehouse=warehouse,
        code=code,
        defaults={"name": label, "kind": Kind.REPAIR},
    )
    if result.kind != Kind.REPAIR:
        raise invalid_location("Код зоны ремонта занят. Проверьте справочник мест хранения.")
    if created:
        barcode.assign_if_empty(result)
    return result


@transaction.atomic
def resolve_main_cell(*, code: str, prefix: str) -> StorageLocation:
    """Ручной адрес можно использовать повторно, автоматический всегда новый."""
    warehouse = (
        Warehouse.objects.select_for_update()
        .filter(kind=WarehouseKind.SERVICE_MAIN, is_active=True)
        .first()
    )
    if not warehouse:
        raise invalid_location("Основной склад недоступен.", "cell_code")
    if prefix:
        stem = prefix.upper() + "-"
        used = set(
            StorageLocation.objects.filter(code__startswith=stem).values_list("code", flat=True)
        )
        number = 1
        while f"{stem}{number:03d}" in used:
            number += 1
        code = f"{stem}{number:03d}"
    else:
        code = code.strip().upper()
        existing = StorageLocation.objects.filter(code=code).first()
        if existing:
            if existing.warehouse_id == warehouse.pk and existing.kind == Kind.CELL:
                return existing
            raise invalid_location(
                "Код занят другим местом хранения. Укажите другой код.", "cell_code"
            )
    return create_location(
        warehouse=warehouse, code=code, kind=Kind.CELL, name=f"Ячейка {code}", parent=None
    )
