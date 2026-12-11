"""Кодирование и разбор цифровых штрихкодов (BR-43, BR-44)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from barcode.codex import Code128
from django.db import models
from rest_framework import status

from apps.clients.models import Warehouse
from apps.common.exceptions import BusinessRuleViolation
from apps.loaners.models import LoanerItem
from apps.orders.models import RepairOrder
from apps.printing.models import LabelTemplate
from apps.warehouse.models import StockLot, StorageLocation

# Префикс → тип объекта (BR-43). Неизвестный префикс — ошибка (BR-44).
_PREFIX_TO_TYPE: dict[str, str] = {
    "1": LabelTemplate.ORDER,
    "2": LabelTemplate.LOT,
    "3": LabelTemplate.LOANER_ITEM,
    "4": LabelTemplate.WAREHOUSE,
    "5": LabelTemplate.LOCATION,
}

_TYPE_TO_PREFIX: dict[str, str] = {v: k for k, v in _PREFIX_TO_TYPE.items()}

_MODEL_TO_TYPE: dict[type[models.Model], str] = {
    RepairOrder: LabelTemplate.ORDER,
    StockLot: LabelTemplate.LOT,
    LoanerItem: LabelTemplate.LOANER_ITEM,
    Warehouse: LabelTemplate.WAREHOUSE,
    StorageLocation: LabelTemplate.LOCATION,
}

_TYPE_TO_MODEL: dict[str, type[models.Model]] = {
    LabelTemplate.ORDER: RepairOrder,
    LabelTemplate.LOT: StockLot,
    LabelTemplate.LOANER_ITEM: LoanerItem,
    LabelTemplate.WAREHOUSE: Warehouse,
    LabelTemplate.LOCATION: StorageLocation,
}

# Фиксированная ширина хвоста id: чётная длина кода для Code128-C.
_ID_WIDTH = 11


@dataclass(frozen=True)
class DecodedBarcode:
    object_type: str
    object_id: int


def object_type_of(obj: models.Model) -> str:
    for model, object_type in _MODEL_TO_TYPE.items():
        if isinstance(obj, model):
            return object_type
    raise BusinessRuleViolation(
        "Для этого объекта штрихкод не предусмотрен",
        code="unsupported_barcode_object",
        rule="BR-43",
        fields={},
    )


def encode(obj: models.Model) -> str:
    """Цифровой код: префикс типа + идентификатор (BR-43)."""
    if obj.pk is None:
        raise BusinessRuleViolation(
            "Нельзя сформировать штрихкод до сохранения объекта",
            code="barcode_requires_id",
            rule="BR-43",
            fields={},
        )
    prefix = _TYPE_TO_PREFIX[object_type_of(obj)]
    return f"{prefix}{int(obj.pk):0{_ID_WIDTH}d}"


def decode(code: str) -> DecodedBarcode:
    """Разбор кода в тип и id. Неизвестный префикс — ошибка (BR-44)."""
    normalized = (code or "").strip()
    if not normalized.isascii() or not normalized.isdecimal() or len(normalized) > 20:
        raise BusinessRuleViolation(
            "Штрихкод должен содержать только цифры",
            code="unknown_barcode",
            rule="BR-44",
            fields={"code": ["Ожидается цифровой код"]},
            status_code=status.HTTP_404_NOT_FOUND,
        )
    prefix = normalized[0]
    object_type = _PREFIX_TO_TYPE.get(prefix)
    if object_type is None:
        raise BusinessRuleViolation(
            f"Неизвестный тип штрихкода (префикс «{prefix}»)",
            code="unknown_barcode",
            rule="BR-44",
            fields={"code": ["Неизвестный префикс"]},
            status_code=status.HTTP_404_NOT_FOUND,
        )
    body = normalized[1:]
    if not body or int(body) > 2**63 - 1:
        raise BusinessRuleViolation(
            "В штрихкоде нет допустимого идентификатора",
            code="unknown_barcode",
            rule="BR-44",
            fields={"code": ["Некорректный код"]},
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return DecodedBarcode(object_type=object_type, object_id=int(body))


def resolve(code: str) -> models.Model:
    """Находит объект по коду. Несуществующий id — ошибка без создания записей (BR-44)."""
    decoded = decode(code)
    model = _TYPE_TO_MODEL[decoded.object_type]
    try:
        return model.objects.get(pk=decoded.object_id)
    except model.DoesNotExist as exc:
        raise BusinessRuleViolation(
            "Объект со штрихкодом не найден",
            code="unknown_barcode",
            rule="BR-44",
            fields={"code": ["Объект не существует"]},
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc


def assign_if_empty(obj: models.Model) -> str:
    """Заполняет barcode при создании, если поле ещё пустое."""
    current = getattr(obj, "barcode", "") or ""
    if current:
        return current
    code = encode(obj)
    obj.barcode = code
    obj.save(update_fields=["barcode", "updated_at"])
    return code


def code128c_modules(digits: str) -> str:
    """
    Модульный рисунок Code128 (подмножество C): строка из «0»/«1».
    Готовые PNG библиотеки не используются — ширина штриха задаётся при отрисовке.
    """
    if not digits or not digits.isdigit():
        raise BusinessRuleViolation(
            "Code128-C принимает только цифры",
            code="invalid_barcode_digits",
            rule="BR-43",
            fields={"digits": ["Только цифры"]},
        )
    # Code128-C кодирует пары цифр; при нечётной длине дополняем ведущим нулём.
    payload = digits if len(digits) % 2 == 0 else f"0{digits}"
    built: list[str] = Code128(payload).build()
    return built[0]


def object_ref(*, template: str, object_id: int) -> str:
    return f"{template}:{object_id}"


def parse_object_ref(ref: str) -> tuple[str, int]:
    template, _, raw_id = ref.partition(":")
    if not template or not raw_id.isdigit():
        raise BusinessRuleViolation(
            "Некорректная ссылка на объект печати",
            code="invalid_object_ref",
            rule="",
            fields={"object_ref": ["Ожидается template:id"]},
        )
    return template, int(raw_id)


def load_by_ref(*, template: str, object_id: int) -> Any:
    model = _TYPE_TO_MODEL.get(template)
    if model is None:
        raise BusinessRuleViolation(
            "Неизвестный шаблон этикетки",
            code="invalid_label_template",
            rule="",
            fields={"template": ["Неизвестный шаблон"]},
        )
    try:
        return model.objects.get(pk=object_id)
    except model.DoesNotExist as exc:
        raise BusinessRuleViolation(
            "Объект для печати не найден",
            code="unknown_barcode",
            rule="BR-44",
            fields={"object_id": ["Объект не существует"]},
            status_code=status.HTTP_404_NOT_FOUND,
        ) from exc
