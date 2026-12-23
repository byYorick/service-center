from collections import defaultdict
from hashlib import sha256

from django.core import signing
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from apps.clients.models import Client, Warehouse, WarehouseKind
from apps.common.exceptions import BusinessRuleViolation
from apps.common.models import DocumentImport
from apps.equipment.models import BoardRevision
from apps.trade.models import Purchase, Supplier, SupplierOffer
from apps.trade.services.offers import save_offer, validate_offer
from apps.trade.services.purchases import PurchaseItemInput, create_draft
from apps.warehouse.models import (
    Part,
    PartAlternative,
    PartVendorCode,
    StorageLocation,
    StorageLocationKind,
)
from apps.warehouse.repair_catalog_models import AlternativeStatus
from apps.warehouse.services import consignment, stock
from apps.warehouse.services.component_spreadsheets import parse_sheet
from apps.warehouse.services.repair_catalog import create_alternative

SALT = "service-center.operations-import"
MAX_LINES = 500


def error(message, *, conflict=False):
    return BusinessRuleViolation(
        message,
        code="stale_document_import" if conflict else "invalid_document_import",
        rule="AR-05",
        status_code=409 if conflict else 400,
    )


def _digest(values):
    return sha256(DjangoJSONEncoder(sort_keys=True).encode(values).encode()).hexdigest()


def _get(qs, label, **filters):
    row = qs.filter(**filters).first()
    if row is None:
        raise error(f"{label} отсутствует или недоступен.")
    return row


def _part(sku):
    return _get(Part.objects.filter(is_active=True), "SKU", sku=sku)


def _opening(row):
    warehouse = _get(Warehouse.objects.filter(is_active=True), "Склад", code=row.pop("warehouse"))
    location_code = row.pop("location", None)
    location = None
    if location_code:
        location = _get(
            StorageLocation.objects.filter(
                warehouse=warehouse,
                kind__in=(StorageLocationKind.CELL, StorageLocationKind.UNPLACED),
            ),
            "Адрес",
            code=location_code,
        )
    owner_id = row.pop("owner", None)
    owner = (
        _get(Client.objects.filter(is_active=True), "Владелец", pk=owner_id) if owner_id else None
    )
    if owner is not None:
        valid = warehouse.kind == WarehouseKind.CLIENT and warehouse.client_id == owner.pk
        if not valid or row["unit_cost"] != 0:
            raise error("Для давальческой позиции нужны склад владельца и нулевая себестоимость.")
    elif (
        warehouse.kind in (WarehouseKind.CLIENT, WarehouseKind.CONSIGNMENT_ZONE)
        or row["client_unit_price"] != 0
    ):
        raise error("Для собственного остатка выберите склад сервиса и не заполняйте цену клиента.")
    return {**row, "warehouse": warehouse, "location": location, "owner": owner}


def _purchase(row):
    if Purchase.objects.filter(
        supplier=row["supplier"], document_number__iexact=row["document_number"]
    ).exists():
        raise error("Закупка с этим номером документа уже есть у поставщика.")
    return row


def _offer(row: dict, *, update: bool, supplied: set[str], lock: bool) -> dict:
    key = {"supplier": row["supplier"], "vendor_sku": row["vendor_sku"]}
    if PartVendorCode.objects.filter(**key).exclude(part=row["part"]).exists():
        raise error("Артикул поставщика связан с другой позицией.")
    offers = SupplierOffer.objects.filter(**key)
    current = (offers.select_for_update(of=("self",)) if lock else offers).first()
    if current:
        if current.part_id != row["part"].pk:
            raise error("Предложение относится к другой номенклатуре.")
        if not update:
            raise error("Артикул уже есть. Для замены цены разрешите обновление предложений.")
        if row["observed_at"] < current.observed_at:
            raise error("В базе уже есть более свежие данные поставщика.")
        if row["currency"] != current.currency and "delivery_cost" not in supplied:
            raise error("При смене валюты укажите стоимость доставки в новой валюте.")
        for field in row.keys() - supplied - {"part"}:
            row[field] = getattr(current, field)
    validate_offer(SupplierOffer(**row))
    return {**row, "existing": current}


def _alternative(row):
    replacement = _part(row.pop("replacement_sku"))
    board_id = row.pop("board", None)
    board = _get(BoardRevision.objects.all(), "Ревизия платы", pk=board_id) if board_id else None
    if row["part"] == replacement:
        raise error("Запчасть не может быть своим аналогом.")
    if PartAlternative.objects.filter(
        part=row["part"], replacement=replacement, board=board
    ).exists():
        raise error("Аналог в этой области уже зарегистрирован.")
    return {
        **row,
        "replacement": replacement,
        "board": board,
        "status": AlternativeStatus.CANDIDATE,
    }


PREPARE = {
    "opening": _opening,
    "purchase": _purchase,
    "alternative": _alternative,
}


def _prepare_row(kind, row, config, supplied):
    part = _part(row.pop("sku"))
    unit = row.pop("unit", None)
    if unit is not None and unit != part.unit:
        raise error("Единица из таблицы не совпадает с единицей номенклатуры.")
    row["part"] = part
    if kind in {"purchase", "offer"}:
        row["supplier"] = _get(
            Supplier.objects.filter(is_active=True), "Поставщик", pk=row["supplier"]
        )
    if kind == "offer":
        return _offer(
            row,
            update=config.get("update_offers", False),
            supplied=supplied,
            lock=config["mode"] == "apply",
        )
    return PREPARE[kind](row)


def _row_key(kind, row):
    if kind == "opening":
        return tuple(
            getattr(row[key], "pk", None) for key in ("part", "warehouse", "location", "owner")
        ) + (row["condition"],)
    if kind == "purchase":
        return (row["supplier"].pk, row["document_number"], row["part"].pk, row["condition"])
    if kind == "offer":
        return (row["supplier"].pk, row["vendor_sku"])
    return (row["part"].pk, row["replacement"].pk, getattr(row["board"], "pk", None))


def _preview_line(number: int, kind: str, row: dict) -> dict:
    part = row["part"]
    if kind == "offer":
        old = row["existing"]
        action = "Обновление" if old else "Предложение"
        previous = f"{old.unit_price} {old.currency} → " if old else ""
        details = (
            f"{row['supplier'].name} · {row['vendor_sku']} · {previous}"
            f"{row['unit_price']} {row['currency']} · до {row['valid_until']}"
        )
    elif kind == "alternative":
        action = "Кандидат в аналоги"
        details = f"{row['replacement'].sku} · {row['replacement'].name} · {row['source']}"
    else:
        if kind == "opening":
            action = "Ввод остатка"
            destination = (
                f"{row['warehouse'].code} · {getattr(row['location'], 'code', 'Без размещения')}"
            )
        else:
            action = "Черновик закупки"
            destination = f"{row['supplier'].name} · № {row['document_number']} от {row['date']}"
        details = f"{destination} · {row['quantity']} {part.unit} × {row['unit_cost']} ₽"
    return {"row": number, "sku": part.sku, "name": part.name, "action": action, "details": details}


def _validate_cells(source: dict, *, formula: bool, serializer: type) -> dict:
    if formula or any(
        isinstance(value, ValueError) or isinstance(value, str) and value.lstrip().startswith("=")
        for value in source.values()
    ):
        raise error("Формулы и ошибочные ячейки недопустимы.")
    for key, value in source.items():
        if isinstance(value, str) and key in {
            "quantity",
            "unit_cost",
            "sale_price",
            "client_unit_price",
            "unit_price",
            "delivery_cost",
            "pack_size",
            "minimum_quantity",
            "order_multiple",
            "available_quantity",
        }:
            source[key] = value.replace(",", ".")
    form = serializer(data=source)
    if not form.is_valid():
        messages = [f"{field}: {values[0]}" for field, values in form.errors.items()]
        raise error(" ".join(messages))
    return form.validated_data


def _plan(sheet, config, input_serializer, *, preview=None):
    fields = input_serializer().fields
    kind = config["kind"]
    columns = config.get("mapping") or {name: name for name in sheet.headers if name in fields}
    if (
        not columns
        or set(columns) - set(sheet.headers)
        or set(columns.values()) - set(fields)
        or len(set(columns.values())) != len(columns)
    ):
        raise error("Проверьте однозначное сопоставление колонок.")
    indexes = {sheet.headers.index(column): field for column, field in columns.items()}
    plan = []
    errors = []
    seen = set()
    purchase_dates = {}
    numbers = {}
    if not sheet.rows or len(sheet.rows) > MAX_LINES:
        raise error(f"Укажите от 1 до {MAX_LINES} строк.")
    for number, cells in sheet.rows:
        source = {
            field: cells[index]
            for index, field in indexes.items()
            if index < len(cells) and cells[index] not in ("", None)
        }
        try:
            values = _validate_cells(
                source, formula=number in sheet.formula_rows, serializer=input_serializer
            )
            row = _prepare_row(kind, values, config, set(source))
            identity = _row_key(kind, row)
            if identity in seen:
                raise error("Позиция повторяется в файле.")
            seen.add(identity)
            if kind == "purchase":
                group = identity[:2]
                key = (group[0], group[1].casefold())
                if numbers.setdefault(key, group[1]) != group[1]:
                    raise error("Укажите номер одного документа в одинаковом регистре.")
                if purchase_dates.setdefault(group, row["date"]) != row["date"]:
                    raise error("У строк одного документа даты должны совпадать.")
            if preview is not None:
                preview.append(_preview_line(number, kind, row))
            plan.append(row)
        except BusinessRuleViolation as exc:
            errors.append({"row": number, "message": str(exc)})
    return plan, errors


def _instance_state(value):
    updated_at = getattr(value, "updated_at", None)
    return (value.pk, updated_at.isoformat() if updated_at else None, str(value))


def _state(rows):
    known = [
        {
            field: _instance_state(value) if hasattr(value, "pk") else value
            for field, value in row.items()
        }
        for row in rows
    ]
    return _digest(known)


def _apply_openings(rows, user, digest):
    for index, row in enumerate(rows, start=1):
        owner = row.pop("owner")
        client_price = row.pop("client_unit_price")
        reference = f"opening:{digest[:20]}-{index}"
        if owner is None:
            stock.receive_opening(**row, user=user, document_ref=reference)
        else:
            warehouse = row.pop("warehouse")
            comment = row.pop("comment")
            row.pop("unit_cost")
            line = consignment.ClientReceiptLineInput(**row, client_unit_price=client_price)
            consignment.receive_from_client(
                client=owner,
                warehouse=warehouse,
                items=[line],
                user=user,
                document_number=reference,
                comment=comment,
            )


def _apply_purchases(rows, user, _digest_value):
    groups = defaultdict(list)
    for row in rows:
        key = (row.pop("supplier"), row.pop("document_number"), row.pop("date"))
        groups[key].append(PurchaseItemInput(**row))
    for (supplier, number, date), items in groups.items():
        create_draft(
            supplier=supplier, document_number=number, date_value=date, items=items, user=user
        )


def _apply_offers(rows, _user, _digest_value):
    for row in rows:
        previous = row.pop("existing")
        save_offer(data=row, offer_id=previous.pk if previous else None)


def _apply_alternatives(rows, user, _digest_value):
    for row in rows:
        create_alternative(user=user, data=row)


APPLY = {
    "opening": _apply_openings,
    "purchase": _apply_purchases,
    "offer": _apply_offers,
    "alternative": _apply_alternatives,
}


def _token(identity, supplied):
    try:
        contents = signing.loads(supplied, salt=SALT, max_age=1800)
    except signing.BadSignature as exc:
        raise error("Проверьте таблицу заново перед применением.", conflict=True) from exc
    if contents["identity"] != identity:
        raise error("Файл или настройки изменились. Проверьте таблицу заново.", conflict=True)
    return contents["state"]


@transaction.atomic
def _apply(sheet, config, fields, digest, user, expected_state):
    if connection.vendor == "postgresql":
        # Согласуем два импорта с пересекающимися ключами документов.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [73540181739])
    receipt = DocumentImport.objects.filter(digest=digest).first()
    if receipt is not None:
        return {**receipt.result, "repeated": True}
    rows, errors = _plan(sheet, config, fields)
    if errors or _state(rows) != expected_state:
        raise error("Данные изменились после проверки. Проверьте таблицу заново.", conflict=True)
    APPLY[config["kind"]](rows, user, digest)
    result = {"total": len(rows), "applied": len(rows), "errors": [], "repeated": False}
    DocumentImport.objects.create(
        digest=digest, kind=config["kind"], applied_by=user, result=result
    )
    return result


def import_documents(*, suffix, raw, config, user, fields):
    sheet = parse_sheet(suffix, raw)
    base = {
        "headers": sheet.headers,
        "total": len(sheet.rows),
        "applied": 0,
        "errors": [],
        "repeated": False,
    }
    if config["mode"] == "inspect":
        return base
    if not config.get("mapping"):
        config = {
            **config,
            "mapping": {name: name for name in sheet.headers if name in fields().fields},
        }
    digest = _digest([suffix, sha256(raw).hexdigest(), config["kind"], config.get("mapping", {})])
    if config["kind"] == "offer" and config.get("update_offers"):
        digest = _digest([digest, "update_offers"])
    identity = _digest([digest, user.pk])
    if config["mode"] == "apply":
        expected = _token(identity, config.get("token", ""))
        return {**base, **_apply(sheet, config, fields, digest, user, expected)}
    receipt = DocumentImport.objects.filter(digest=digest).first()
    preview = []
    rows, errors = (
        ([], []) if receipt is not None else _plan(sheet, config, fields, preview=preview)
    )
    result = {**base, "preview": preview, "errors": errors, "repeated": receipt is not None}
    if not errors:
        result["token"] = signing.dumps({"identity": identity, "state": _state(rows)}, salt=SALT)
    return result
