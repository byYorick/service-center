from __future__ import annotations

from dataclasses import asdict
from typing import Any

from django.db import transaction

from apps.warehouse.models import (
    Manufacturer,
    Part,
    PartMarking,
    PartParameterDefinition,
    PartParameterValue,
)
from apps.warehouse.services.component_parameters import (
    bounded_text,
    category_tree,
    invalid,
    parameter_data,
)


def identifier_key(value: str) -> str:
    return value.strip().casefold()


def marking_values(markings: list[str]) -> dict[str, str]:
    if len(markings) > 30:
        raise invalid("markings", "Допустимо до 30 маркировок на позицию.")
    result = {}
    for item in markings:
        text = bounded_text(item, "markings", 80, required=True)
        key = identifier_key(text)
        if key in result:
            raise invalid("markings", "Маркировка повторяется в карточке.")
        result[key] = text
    return result


@transaction.atomic
def ensure_manufacturer(name: str) -> Manufacturer:
    name = bounded_text(name, "name", 120, required=True)
    manufacturer, _ = Manufacturer.objects.get_or_create(
        key=identifier_key(name),
        defaults={"name": name},
    )
    return manufacturer


@transaction.atomic
def update_component(*, part_id: int, data: dict[str, Any]) -> None:
    part = Part.objects.select_for_update().get(pk=part_id)
    metadata = {
        key: data[key]
        for key in ("manufacturer_id", "mpn", "package", "target_stock")
        if key in data
    }
    manufacturer_id = metadata.get("manufacturer_id")
    if manufacturer_id is not None and not Manufacturer.objects.filter(pk=manufacturer_id).exists():
        raise invalid("manufacturer_id", "Производитель не найден.")
    for name, limit in (("mpn", 128), ("package", 80)):
        if name in metadata:
            metadata[name] = bounded_text(metadata[name], name, limit)
    if metadata.get("target_stock") is not None and metadata["target_stock"] < 0:
        raise invalid("target_stock", "Целевой остаток не может быть отрицательным.")
    if metadata:
        for name, value in metadata.items():
            setattr(part, name, value)
        fields = ["manufacturer" if name == "manufacturer_id" else name for name in metadata]
        part.save(update_fields=[*fields, "updated_at"])
    if "markings" in data:
        markings = marking_values(data["markings"])
        part.markings.all().delete()
        PartMarking.objects.bulk_create(
            [PartMarking(part=part, text=text, key=key) for key, text in markings.items()]
        )
    if "parameters" in data:
        _save_parameters(part, data["parameters"])


def _save_parameters(part: Part, items: list[dict[str, Any]]) -> None:
    codes = [item["code"] for item in items]
    if len(set(codes)) != len(codes):
        raise invalid("parameters", "Код параметра повторяется.")
    definitions = PartParameterDefinition.objects.in_bulk(codes, field_name="code")
    tree = category_tree()
    for item in items:
        code = item["code"]
        definition = definitions.get(code)
        if definition is None:
            raise invalid("parameters", f"Параметр «{code}» отсутствует в справочнике.")
        if item.get("remove"):
            part.parameters.filter(definition=definition).delete()
            continue
        if not tree.includes(definition, part.category_id):
            raise invalid("parameters", f"Параметр «{code}» неприменим к категории позиции.")
        values = asdict(parameter_data(definition, item))
        PartParameterValue.objects.update_or_create(
            part=part, definition=definition, defaults=values
        )
