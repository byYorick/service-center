from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any

from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.warehouse.models import (
    Manufacturer,
    Part,
    PartMarking,
    PartParameterDefinition,
    PartParameterValue,
)
from apps.warehouse.services.component_import_rows import PARAMETER_INFO, ImportRow, decode_row
from apps.warehouse.services.component_parameters import CategoryTree, category_tree, invalid
from apps.warehouse.services.component_spreadsheets import BASE_COLUMNS, Spreadsheet, parse_sheet
from apps.warehouse.services.components import identifier_key

SIGNING_SALT = "warehouse.component-import"
BATCH_SIZE = 500


def _digest(data: Any) -> str:
    encoded = json.dumps(data, sort_keys=True, default=str, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _conflict(detail: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(detail, code="component_import_conflict", rule="", status_code=409)


def _mapping(
    sheet: Spreadsheet, config: dict, columns: set[str]
) -> tuple[dict[int, str], set[str]]:
    provided = config.get("mapping")
    if provided is None:
        provided = {header: header for header in sheet.headers if header in columns}
    if set(provided) - set(sheet.headers) or set(provided.values()) - columns:
        raise invalid("mapping", "Сопоставление содержит неизвестные колонки.")
    if "sku" not in provided.values() or len(set(provided.values())) != len(provided):
        raise invalid("mapping", "Сопоставьте SKU и выбирайте каждое поле только один раз.")
    editable = set(provided.values()) - PARAMETER_INFO - {"sku"}
    updates = set(config.get("update_fields", editable))
    if updates - editable:
        raise invalid("update_fields", "Выберите обновляемые поля среди сопоставленных колонок.")
    return {i: provided[key] for i, key in enumerate(sheet.headers) if key in provided}, updates


@dataclass
class ImportPlan:
    report: dict
    parts: list[tuple[Part, dict]] = field(default_factory=list)
    markings: dict[str, dict[str, str]] = field(default_factory=dict)
    parameters: list[tuple[str, PartParameterDefinition, dict]] = field(default_factory=list)
    previous: dict[str, Any] = field(default_factory=dict)


def _error(number: int, sku: str, exc: BusinessRuleViolation) -> dict:
    fields = list(exc.fields)
    return {"row": number, "sku": sku, "field": fields[0] if fields else "", "message": exc.detail}


def _read_rows(
    sheet: Spreadsheet, mapping: dict, definitions: dict, report: dict
) -> list[ImportRow]:
    decoded = []
    for number, cells in sheet.rows:
        try:
            if number in sheet.formula_rows:
                raise invalid("file", "Формулы в строках недопустимы.")
            decoded.append(decode_row(number, cells, mapping, definitions))
        except BusinessRuleViolation as exc:
            report["errors"].append(_error(number, "", exc))
    duplicates = {sku for sku, count in Counter(row.sku for row in decoded).items() if count > 1}
    for row in decoded:
        if row.sku in duplicates:
            exc = invalid("sku", "SKU повторяется во входной таблице.")
            report["errors"].append(_error(row.number, row.sku, exc))
    return [row for row in decoded if row.sku not in duplicates]


def _markings_by_part(parts: dict) -> dict:
    markings = defaultdict(dict)
    for part, key, value in PartMarking.objects.filter(part__in=parts.values()).values_list(
        "part_id",
        "key",
        "text",
    ):
        markings[part][key] = value
    return markings


def _plan(
    plan: ImportPlan,
    rows: list[ImportRow],
    definitions: dict,
    updates: set[str],
    *,
    lock: bool,
) -> None:
    skus = [row.sku for row in rows]
    query = Part.objects.filter(Q(sku__in=skus) | Q(article__in=skus)).order_by("pk")
    if lock:
        query = query.select_for_update()
    matches = list(query)
    parts = {part.sku: part for part in matches}
    articles = {part.article: part for part in matches}
    manufacturers = {
        manufacturer.pk: manufacturer.key
        for manufacturer in Manufacturer.objects.filter(
            pk__in={part.manufacturer_id for part in parts.values() if part.manufacturer_id},
        )
    }
    tree = category_tree(lock=lock)
    markings = _markings_by_part(parts)
    values = {
        (value.part_id, value.definition_id): value
        for value in PartParameterValue.objects.filter(
            part__in=parts.values(), definition__in=definitions.values()
        )
    }
    for row in rows:
        try:
            part = parts.get(row.sku)
            if part is None and row.sku in articles:
                raise invalid(
                    "sku", f"Артикул уже используется позицией с SKU «{articles[row.sku].sku}»."
                )
            _plan_row(plan, row, part, tree, definitions, updates, manufacturers, markings, values)
        except BusinessRuleViolation as exc:
            plan.report["errors"].append(_error(row.number, row.sku, exc))


def _plan_row(
    plan: ImportPlan,
    row: ImportRow,
    part: Part | None,
    tree: CategoryTree,
    definitions: dict,
    updates: set[str],
    manufacturers: dict,
    markings: dict,
    values: dict,
) -> None:
    is_new = part is None
    fields = (
        dict(row.fields)
        if is_new
        else {key: value for key, value in row.fields.items() if key in updates}
    )
    if is_new:
        if "name" not in fields:
            raise invalid("name", "Для новой позиции укажите наименование.")
        part = Part(sku=row.sku, article=row.sku)
    category = fields.get("category_id", part.category_id)
    if category is not None and category not in tree.parents:
        raise invalid("category_id", "Категория не найдена.")
    selected_parameters = {
        code: asdict(value)
        for code, value in row.parameters.items()
        if is_new or f"param.{code}" in updates
    }
    for code in selected_parameters:
        if not tree.includes(definitions[code], category):
            raise invalid(f"param.{code}", "Параметр неприменим к категории позиции.")
    previous = {}
    changed_fields = _part_changes(plan, row, part, fields, manufacturers, markings, previous)
    for code, data in selected_parameters.items():
        definition = definitions[code]
        existing = values.get((part.pk, definition.pk))
        old_data = {key: getattr(existing, key) for key in data} if existing else None
        if data != old_data:
            previous[f"param.{code}"] = old_data
            plan.parameters.append((row.sku, definition, data))
    if is_new or changed_fields:
        plan.parts.append((part, changed_fields))
    if is_new or previous:
        plan.previous[row.sku] = [part.pk, previous]
    outcome = "created" if is_new else ("updated" if previous else "unchanged")
    plan.report[outcome] += 1
    plan.report["preview"].append(
        {
            "row": row.number,
            "sku": row.sku,
            "name": fields.get("name", part.name),
            "action": outcome,
            "fields": sorted(previous),
        }
    )


def _part_changes(
    plan: ImportPlan,
    row: ImportRow,
    part: Part,
    fields: dict,
    manufacturers: dict,
    markings: dict,
    previous: dict,
) -> dict:
    changed = {}
    for key, new in fields.items():
        if key == "manufacturer":
            old = manufacturers.get(part.manufacturer_id)
            differs = old != identifier_key(new)
        elif key == "markings":
            old = markings.get(part.pk, {})
            differs = old != new
        else:
            old = getattr(part, key)
            differs = old != new or (part.pk is None and key == "name")
        if differs:
            previous[key] = old
            if key == "markings":
                plan.markings[row.sku] = new
            else:
                changed[key] = new
    return changed


def _persist(plan: ImportPlan) -> None:
    names = {
        identifier_key(fields["manufacturer"]): fields["manufacturer"]
        for _, fields in plan.parts
        if "manufacturer" in fields
    }
    Manufacturer.objects.bulk_create(
        [Manufacturer(key=key, name=name) for key, name in sorted(names.items())],
        ignore_conflicts=True,
        batch_size=BATCH_SIZE,
    )
    manufacturers = Manufacturer.objects.in_bulk(names, field_name="key")
    to_create = []
    to_update = defaultdict(list)
    for part, fields in plan.parts:
        updated_fields = []
        for key, value in fields.items():
            if key == "manufacturer":
                value = manufacturers[identifier_key(value)]
            setattr(part, key, value)
            updated_fields.append("category" if key == "category_id" else key)
        if part.pk is None:
            to_create.append(part)
        else:
            part.updated_at = timezone.now()
            to_update[tuple(sorted(updated_fields))].append(part)
    Part.objects.bulk_create(sorted(to_create, key=lambda part: part.sku), batch_size=BATCH_SIZE)
    for fields, parts in to_update.items():
        Part.objects.bulk_update(parts, [*fields, "updated_at"], batch_size=BATCH_SIZE)
    skus = set(plan.markings) | {sku for sku, _, _ in plan.parameters}
    part_ids = dict(Part.objects.filter(sku__in=skus).values_list("sku", "pk"))
    PartMarking.objects.filter(part_id__in=[part_ids[sku] for sku in plan.markings]).delete()
    PartMarking.objects.bulk_create(
        [
            PartMarking(part_id=part_ids[sku], key=key, text=text)
            for sku, pairs in plan.markings.items()
            for key, text in pairs.items()
        ],
        batch_size=BATCH_SIZE,
    )
    PartParameterValue.objects.bulk_create(
        [
            PartParameterValue(part_id=part_ids[sku], definition=definition, **data)
            for sku, definition, data in plan.parameters
        ],
        update_conflicts=True,
        unique_fields=("part", "definition"),
        batch_size=BATCH_SIZE,
        update_fields=(
            "number",
            "range_end",
            "text",
            "boolean",
            "source",
            "conditions",
            "confidence",
            "updated_at",
        ),
    )


def inspect_or_import(*, suffix: str, data: bytes, config: dict, user_id: int) -> dict:
    mode = config["mode"]
    sheet = parse_sheet(suffix, data)
    definitions = {
        definition.code: definition for definition in PartParameterDefinition.objects.all()
    }
    columns = [*BASE_COLUMNS, *(f"param.{code}" for code in definitions)]
    report = {
        "headers": sheet.headers,
        "available_fields": columns,
        "total": len(sheet.rows),
        "created": 0,
        "updated": 0,
        "unchanged": 0,
        "errors": [],
        "preview": [],
    }
    if mode == "inspect":
        return report
    mapping, updates = _mapping(sheet, config, set(columns))
    rows = _read_rows(sheet, mapping, definitions, report)
    identity = _digest(
        (suffix, hashlib.sha256(data).hexdigest(), mapping, sorted(updates), user_id)
    )
    apply = mode == "apply"
    token_data = _validate_token(config.get("token"), identity) if apply else None
    selected_definitions = {
        code: definition
        for code, definition in definitions.items()
        if f"param.{code}" in mapping.values()
    }
    try:
        with transaction.atomic():
            plan = ImportPlan(report)
            _plan(plan, rows, selected_definitions, updates, lock=apply)
            report["errors"].sort(key=lambda row: row["row"])
            if report["errors"]:
                return report
            state = _digest(plan.previous)
            if apply:
                if plan.previous and state != token_data["state"]:
                    raise _conflict(
                        "Каталог изменился после проверки. Повторите предварительный просмотр."
                    )
                if plan.previous:
                    _persist(plan)
            else:
                report["token"] = signing.dumps(
                    {"file": identity, "state": state}, salt=SIGNING_SALT
                )
    except IntegrityError as exc:
        if not apply:
            raise
        raise _conflict(
            "Каталог изменился во время импорта. Повторите предварительный просмотр."
        ) from exc
    return report


def _validate_token(token: str | None, identity: str) -> dict:
    try:
        contents = signing.loads(token or "", salt=SIGNING_SALT, max_age=1800)
    except signing.BadSignature as exc:
        raise _conflict(
            "Срок предварительного просмотра истёк или подтверждение отсутствует."
        ) from exc
    if contents["file"] != identity:
        raise _conflict(
            "Файл, сопоставление или поля изменились. Повторите предварительный просмотр."
        )
    return contents
