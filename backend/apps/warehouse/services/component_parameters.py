from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import (
    ParameterKind,
    PartCategory,
    PartParameterDefinition,
    PartParameterValue,
)

# Все множители заданы относительно первой единицы в группе.
UNIT_GROUPS = (
    {"": "1"},
    {"V": "1", "mV": ".001", "kV": "1000"},
    {"A": "1", "mA": ".001", "µA": ".000001"},
    {"Ω": "1", "mΩ": ".001", "kΩ": "1000", "MΩ": "1000000"},
    {"F": "1", "mF": ".001", "µF": ".000001", "nF": ".000000001", "pF": ".000000000001"},
    {"H": "1", "mH": ".001", "µH": ".000001", "nH": ".000000001"},
    {"Hz": "1", "kHz": "1000", "MHz": "1000000", "GHz": "1000000000"},
    {"W": "1", "mW": ".001", "kW": "1000"},
    {"s": "1", "ms": ".001", "µs": ".000001", "ns": ".000000001"},
    {"C": "1", "mC": ".001", "µC": ".000001", "nC": ".000000001"},
    {"mm": "1", "cm": "10", "m": "1000"},
    {"°C": "1"},
    {"%": "1"},
    {"°C/W": "1"},
    {"rpm": "1"},
)
UNITS = {unit: group for group in UNIT_GROUPS for unit in group}
NUMERIC_KINDS = {ParameterKind.NUMBER, ParameterKind.RANGE}


def invalid(field: str, detail: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(
        detail,
        code="invalid_component",
        rule="",
        fields={field: [detail]},
    )


def bounded_text(value: Any, field: str, limit: int, *, required: bool = False) -> str:
    if not isinstance(value, str):
        raise invalid(field, "Ожидается текст.")
    value = value.strip()
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise invalid(field, "Управляющие символы недопустимы.")
    if len(value) > limit or (required and not value):
        raise invalid(field, f"Заполните поле текстом длиной до {limit} символов.")
    return value


def unit_symbol(unit: str) -> str:
    symbol = unit.strip().replace("μ", "µ").replace("Ohm", "Ω").replace("ohm", "Ω")
    if symbol.startswith("u") and f"µ{symbol[1:]}" in UNITS:
        symbol = f"µ{symbol[1:]}"
    return symbol


def unit_choices(unit: str) -> list[str]:
    return list(UNITS[unit]) if unit else []


def normalize_number(raw: Any, unit: str, canonical: str) -> Decimal:
    unit = unit_symbol(unit) or canonical
    group = UNITS[canonical]
    if unit not in group:
        raise invalid("unit", f"Единица «{unit}» несовместима с «{canonical or 'без единицы'}».")
    try:
        value = Decimal(str(raw))
        if not value.is_finite() or (value and not -35 <= value.adjusted() <= 35):
            raise InvalidOperation
        result = value * Decimal(group[unit]) / Decimal(group[canonical])
        rounded = result.quantize(Decimal("0.000000000000001"))
        if result != rounded or abs(rounded) >= Decimal("1000000000000"):
            raise InvalidOperation
    except InvalidOperation as exc:
        raise invalid("number", "Укажите число допустимой точности и величины.") from exc
    return rounded


class CategoryTree:
    def __init__(self, parents: Mapping[int, int | None]):
        self.parents = parents

    def ancestors(self, category_id: int | None) -> set[int]:
        visited = set()
        while category_id is not None:
            if category_id in visited:
                raise invalid("category_id", "Дерево категорий содержит цикл.")
            visited.add(category_id)
            category_id = self.parents.get(category_id)
        return visited

    def includes(self, definition: PartParameterDefinition, category_id: int | None) -> bool:
        return definition.category_id is None or definition.category_id in self.ancestors(
            category_id
        )


def category_tree(*, lock: bool = False) -> CategoryTree:
    categories = PartCategory.objects.order_by("pk")
    if lock:
        categories = categories.select_for_update(no_key=True)
    return CategoryTree(dict(categories.values_list("pk", "parent_id")))


@transaction.atomic
def create_definition(
    *,
    code: str,
    name: str,
    kind: str,
    unit: str,
    options: list[str],
    category_id: int | None,
) -> PartParameterDefinition:
    unit = unit_symbol(unit)
    if unit not in UNITS or (unit and kind not in NUMERIC_KINDS):
        raise invalid("unit", "Выберите допустимую каноническую единицу для числового параметра.")
    options = [bounded_text(option, "options", 120, required=True) for option in options]
    if (kind == ParameterKind.ENUM) != bool(options) or len(set(options)) != len(options):
        raise invalid("options", "Для списка укажите неповторяющиеся варианты.")
    if category_id is not None and not PartCategory.objects.filter(pk=category_id).exists():
        raise invalid("category_id", "Категория не найдена.")
    definition, created = PartParameterDefinition.objects.get_or_create(
        code=code,
        defaults={
            "name": name,
            "kind": kind,
            "unit": unit,
            "options": options,
            "category_id": category_id,
        },
    )
    if not created:
        raise invalid("code", "Параметр с таким кодом уже существует.")
    return definition


@dataclass(frozen=True)
class ParameterData:
    number: Decimal | None = None
    range_end: Decimal | None = None
    text: str = ""
    boolean: bool | None = None
    source: str = ""
    conditions: str = ""
    confidence: int | None = None


def parameter_data(
    definition: PartParameterDefinition, payload: Mapping[str, Any]
) -> ParameterData:
    number, end = payload.get("number"), payload.get("range_end")
    text = bounded_text(payload.get("text", ""), "text", 255)
    boolean, unit = payload.get("boolean"), payload.get("unit", "")
    source = bounded_text(payload.get("source", ""), "source", 255)
    conditions = bounded_text(payload.get("conditions", ""), "conditions", 255)
    confidence = payload.get("confidence")
    if confidence is not None and (type(confidence) is not int or not 0 <= confidence <= 100):
        raise invalid("confidence", "Уверенность должна быть целым числом от 0 до 100.")
    if definition.kind in NUMERIC_KINDS:
        if (
            text
            or boolean is not None
            or (definition.kind == ParameterKind.NUMBER and end is not None)
        ):
            raise invalid("number", "Тип значения не совпадает с определением параметра.")
        if definition.kind == ParameterKind.RANGE and (number is None) != (end is None):
            raise invalid("range_end", "Укажите обе границы диапазона.")
        if number is not None:
            number = normalize_number(number, unit, definition.unit)
        if end is not None:
            end = normalize_number(end, unit, definition.unit)
            if end < number:
                raise invalid("range_end", "Верхняя граница должна быть не меньше нижней.")
    else:
        if number is not None or end is not None or unit:
            raise invalid("number", "Тип значения не совпадает с определением параметра.")
        if definition.kind == ParameterKind.BOOLEAN:
            if text or (boolean is not None and type(boolean) is not bool):
                raise invalid("boolean", "Выберите «Да», «Нет» или «Неизвестно».")
        elif boolean is not None or (
            definition.kind == ParameterKind.ENUM and text and text not in definition.options
        ):
            raise invalid("text", "Выберите значение из допустимых вариантов.")
    return ParameterData(number, end, text, boolean, source, conditions, confidence)


def _plain_number(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def format_parameter_value(value: PartParameterValue) -> str:
    definition = value.definition
    if value.number is not None:
        number = _plain_number(value.number)
        if value.range_end is not None:
            number = f"{number}–{_plain_number(value.range_end)}"
        return " ".join(part for part in (number, definition.unit) if part)
    if value.boolean is not None:
        return "Да" if value.boolean else "Нет"
    return value.text
