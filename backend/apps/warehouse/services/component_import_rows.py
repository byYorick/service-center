from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from apps.warehouse.models import ParameterKind, PartParameterDefinition
from apps.warehouse.services.component_parameters import (
    NUMERIC_KINDS,
    ParameterData,
    bounded_text,
    invalid,
    parameter_data,
)
from apps.warehouse.services.components import marking_values

PART_TEXT_LENGTHS = {
    "sku": 64,
    "name": 255,
    "manufacturer": 120,
    "mpn": 128,
    "package": 80,
    "unit": 16,
}
PART_DECIMAL_PLACES = {"sale_price": 2, "min_stock": 3, "target_stock": 3}
PARAMETER_INFO = {"parameter_source", "parameter_conditions", "parameter_confidence"}
NUMBER = r"[+-]?(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)(?:[Ee][+-]?[0-9]{1,3})?"
NUMERIC_CELL = re.compile(
    rf"^(?P<number>{NUMBER})(?:\s*\.\.\s*(?P<end>{NUMBER}))?\s*(?P<unit>[^\s\d.]+)?$"
)
INTEGER = re.compile(r"^[0-9]{1,10}$")
TRUE_TEXT = {"true", "да", "1"}
FALSE_TEXT = {"false", "нет", "0"}


@dataclass
class ImportRow:
    number: int
    sku: str
    fields: dict[str, Any] = field(default_factory=dict)
    parameters: dict[str, ParameterData] = field(default_factory=dict)


def _cell_text(value: Any, column: str) -> str:
    if column in ("sku", "mpn", "markings") and not isinstance(value, str):
        raise invalid(column, "Задайте идентификатор в формате «Текст» в Excel.")
    if not isinstance(value, (str, int, Decimal, bool)):
        raise invalid(column, "Тип ячейки не поддерживается. Используйте текст или число.")
    text = str(value).strip()
    if text.startswith(("=", "@")) or (
        text.startswith(("+", "-")) and len(text) > 1 and not NUMERIC_CELL.fullmatch(text)
    ):
        raise invalid(column, "Формулы недопустимы.")
    return text


def _part_decimal(column: str, text: str) -> Decimal:
    places = PART_DECIMAL_PLACES[column]
    try:
        if not re.fullmatch(NUMBER, text):
            raise InvalidOperation
        value = Decimal(text.replace(",", "."))
        limit = Decimal(10) ** (12 - places)
        if not value.is_finite() or not 0 <= value < limit:
            raise InvalidOperation
        rounded = value.quantize(Decimal(1).scaleb(-places))
        if value != rounded:
            raise InvalidOperation
    except InvalidOperation as exc:
        raise invalid(
            column, f"Укажите неотрицательное число с точностью до {places} знаков."
        ) from exc
    return rounded


def _integer(column: str, text: str) -> int:
    if not INTEGER.fullmatch(text):
        raise invalid(column, "Укажите целое неотрицательное число.")
    value = int(text)
    if value > 2_147_483_647:
        raise invalid(column, "Число превышает допустимый диапазон.")
    return value


def _parameter_cell(definition: PartParameterDefinition, text: str, info: dict) -> ParameterData:
    payload = dict(info)
    if text.casefold() == "null" and definition.kind != ParameterKind.TEXT:
        return parameter_data(definition, payload)
    if definition.kind in NUMERIC_KINDS:
        match = NUMERIC_CELL.fullmatch(text)
        if match is None:
            raise invalid("number", "Укажите число или диапазон «низ..верх», затем единицу.")
        payload.update(
            number=match["number"].replace(",", "."),
            range_end=match["end"].replace(",", ".") if match["end"] else None,
            unit=match["unit"] or "",
        )
    elif definition.kind == ParameterKind.BOOLEAN:
        key = text.casefold()
        if key not in TRUE_TEXT | FALSE_TEXT:
            raise invalid("boolean", "Допустимы true/false, да/нет, 1/0 или null.")
        payload["boolean"] = key in TRUE_TEXT
    else:
        payload["text"] = text
    return parameter_data(definition, payload)


def decode_row(
    number: int,
    cells: tuple,
    mapping: dict[int, str],
    definitions: dict[str, PartParameterDefinition],
) -> ImportRow:
    raw = {
        column: _cell_text(cells[index], column)
        for index, column in mapping.items()
        if index < len(cells) and cells[index] not in (None, "")
    }
    sku = bounded_text(raw.pop("sku", ""), "sku", PART_TEXT_LENGTHS["sku"], required=True)
    row = ImportRow(number, sku)
    info = {
        "source": raw.get("parameter_source", ""),
        "conditions": raw.get("parameter_conditions", ""),
    }
    if raw.get("parameter_confidence"):
        info["confidence"] = _integer("parameter_confidence", raw["parameter_confidence"])
    for column, value in raw.items():
        if not value or column in PARAMETER_INFO:
            continue
        if column.startswith("param."):
            code = column.removeprefix("param.")
            row.parameters[code] = _parameter_cell(definitions[code], value, info)
        elif column in PART_TEXT_LENGTHS:
            row.fields[column] = bounded_text(value, column, PART_TEXT_LENGTHS[column])
        elif column in PART_DECIMAL_PLACES:
            row.fields[column] = _part_decimal(column, value)
        elif column == "category_id":
            row.fields[column] = _integer(column, value)
        elif column == "markings":
            row.fields[column] = marking_values(value.split("|"))
    return row
