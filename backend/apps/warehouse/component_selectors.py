from __future__ import annotations

from typing import Any

from django.db.models import Exists, OuterRef, Q, QuerySet

from apps.warehouse.models import (
    ParameterKind,
    Part,
    PartCategory,
    PartMarking,
    PartParameterDefinition,
    PartParameterValue,
    PartVendorCode,
)
from apps.warehouse.services.component_parameters import (
    NUMERIC_KINDS,
    category_tree,
    invalid,
    normalize_number,
)
from apps.warehouse.services.components import identifier_key


def component_detail(part: Part) -> dict[str, Any]:
    scope = category_tree().ancestors(part.category_id)
    codes = [
        code
        for template in PartCategory.objects.filter(pk__in=scope).values_list("template", flat=True)
        for code in template
    ]
    rank = {code: index for index, code in enumerate(codes)}
    definitions = list(
        PartParameterDefinition.objects.filter(
            (Q(category_id__isnull=True) & ~Q(code__startswith="sc_"))
            | Q(category_id__in=scope)
            | Q(code__in=codes),
        )
    )
    definitions.sort(key=lambda item: (rank.get(item.code, len(rank)), item.name, item.pk))
    return {
        "storage_locations": part.storage_locations.select_related("parent", "warehouse"),
        "vendor_codes": part.vendor_codes.select_related("supplier").order_by("pk"),
        "manufacturer_id": part.manufacturer_id,
        "mpn": part.mpn,
        "package": part.package,
        "target_stock": part.target_stock,
        "markings": [marking.text for marking in part.markings.all()],
        "parameters": part.parameters.select_related("definition"),
        "definitions": definitions,
        "attachments": part.attachments.all(),
    }


def search_components(queryset: QuerySet, term: str) -> QuerySet:
    markings = PartMarking.objects.filter(
        part_id=OuterRef("pk"), key__contains=identifier_key(term)
    )
    return queryset.filter(
        Q(article__icontains=term)
        | Q(name__icontains=term)
        | Q(sku__icontains=term)
        | Q(mpn__icontains=term)
        | Q(manufacturer__name__icontains=term)
        | Exists(PartVendorCode.objects.filter(part_id=OuterRef("pk"), vendor_sku__icontains=term))
        | Exists(markings)
    )


def filter_identifier(queryset: QuerySet, identifier: str) -> QuerySet:
    markings = PartMarking.objects.filter(part_id=OuterRef("pk"), key=identifier_key(identifier))
    return queryset.filter(Q(sku__iexact=identifier) | Q(mpn__iexact=identifier) | Exists(markings))


def filter_parameter(queryset: QuerySet, data: dict[str, Any]) -> QuerySet:
    code = data.get("parameter", "")
    if not code:
        if any(
            key in data
            for key in ("parameter_min", "parameter_max", "parameter_unit", "parameter_value")
        ):
            raise invalid("parameter", "Укажите код параметра.")
        return queryset
    definition = PartParameterDefinition.objects.filter(code=code).first()
    if definition is None:
        raise invalid("parameter", "Параметр не найден.")
    values = PartParameterValue.objects.filter(part_id=OuterRef("pk"), definition=definition)
    if definition.kind in NUMERIC_KINDS:
        values = _filter_number(values, definition, data)
    else:
        values = _filter_scalar(values, definition, data)
    return queryset.filter(Exists(values))


def _filter_number(
    values: QuerySet, definition: PartParameterDefinition, data: dict[str, Any]
) -> QuerySet:
    if "parameter_value" in data:
        raise invalid("parameter_value", "Для числового параметра укажите границы.")
    values = values.filter(number__isnull=False)
    unit = data.get("parameter_unit", "")
    raw_min, raw_max = data.get("parameter_min"), data.get("parameter_max")
    low = normalize_number(raw_min, unit, definition.unit) if raw_min is not None else None
    high = normalize_number(raw_max, unit, definition.unit) if raw_max is not None else None
    if unit and low is None and high is None:
        raise invalid("parameter_unit", "Укажите хотя бы одну числовую границу.")
    if low is not None and high is not None and low > high:
        raise invalid("parameter_max", "Верхняя граница должна быть не меньше нижней.")
    if low is not None:
        field = "range_end" if definition.kind == ParameterKind.RANGE else "number"
        values = values.filter(**{f"{field}__gte": low})
    if high is not None:
        values = values.filter(number__lte=high)
    return values


def _filter_scalar(
    values: QuerySet, definition: PartParameterDefinition, data: dict[str, Any]
) -> QuerySet:
    if any(key in data for key in ("parameter_min", "parameter_max", "parameter_unit")):
        raise invalid("parameter", "Для этого параметра укажите значение вместо границ.")
    raw = data.get("parameter_value")
    if definition.kind == ParameterKind.BOOLEAN:
        if raw is None:
            return values.filter(boolean__isnull=False)
        if raw not in ("true", "false"):
            raise invalid("parameter_value", "Для логического параметра укажите true или false.")
        return values.filter(boolean=raw == "true")
    if raw is None:
        return values.exclude(text="")
    return (
        values.filter(text=raw)
        if definition.kind == ParameterKind.ENUM
        else values.filter(text__icontains=raw)
    )


def filter_category(queryset: QuerySet, value: int) -> QuerySet:
    tree = category_tree()
    return queryset.filter(
        category_id__in=[pk for pk in tree.parents if value in tree.ancestors(pk)]
    )
