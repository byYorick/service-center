from __future__ import annotations

from typing import TYPE_CHECKING

from django.db import transaction

from apps.equipment.services.catalog import invalid_equipment, validate_identification
from apps.orders.selectors import intake_locations
from apps.orders.services.orders import lock_editable_order

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.orders.models import RepairOrder
    from apps.warehouse.models import StorageLocation


def validate_device_location(location: StorageLocation | None) -> None:
    if location is not None and not intake_locations().filter(pk=location.pk).exists():
        raise invalid_equipment(
            "device_location", "Выберите полку или ячейку основного склада сервиса."
        )


@transaction.atomic
def update_equipment(*, order: RepairOrder, user: User, fields: dict) -> RepairOrder:
    order = lock_editable_order(order=order, user=user)
    if "equipment_model" in fields and fields["equipment_model"] != order.equipment_model:
        order.equipment_revision = None
        order.fault_code = None
        order.board_revision = None
    if "equipment_revision" in fields and fields["equipment_revision"] != order.equipment_revision:
        order.board_revision = None
        if order.fault_code_id and order.fault_code.equipment_revision_id:
            order.fault_code = None
    for name in (
        "equipment_model",
        "equipment_revision",
        "board_revision",
        "fault_code",
        "device_location",
    ):
        if name in fields:
            setattr(order, name, fields[name])
    validate_identification(order.equipment_model_id, order.equipment_revision_id)
    if (
        order.board_revision_id
        and order.board_revision.equipment_revision_id != order.equipment_revision_id
    ):
        raise invalid_equipment(
            "board_revision", "Плата должна относиться к выбранной ревизии оборудования."
        )
    if order.fault_code_id:
        fault = order.fault_code
        if fault.equipment_model_id != order.equipment_model_id or (
            fault.equipment_revision_id is not None
            and fault.equipment_revision_id != order.equipment_revision_id
        ):
            raise invalid_equipment(
                "fault_code", "Код ошибки не относится к выбранной модели или ревизии."
            )
    validate_device_location(order.device_location)
    order.save(
        update_fields=[
            "equipment_model",
            "equipment_revision",
            "board_revision",
            "fault_code",
            "device_location",
            "updated_at",
        ]
    )
    return order
