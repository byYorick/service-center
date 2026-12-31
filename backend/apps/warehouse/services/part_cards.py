from django.db import transaction
from django.db.models import Q

from apps.trade.models import Supplier, SupplierOffer
from apps.warehouse.models import (
    ArticleSequence,
    Part,
    PartCategory,
    PartVendorCode,
    StorageLocation,
)
from apps.warehouse.services.component_parameters import invalid
from apps.warehouse.services.components import ensure_manufacturer, update_component
from apps.warehouse.services.storage_locations import resolve_main_cell


def category_prefix(category: PartCategory | None) -> str:
    if not category:
        raise invalid("category_id", "Выберите категорию для автоматической нумерации.")
    while not category.prefix and category.parent_id:
        category = category.parent
    return category.prefix or f"P{category.pk}"


def next_article(category: PartCategory | None) -> str:
    prefix = category_prefix(category)
    counter, _ = ArticleSequence.objects.select_for_update().get_or_create(prefix=prefix)
    while True:
        counter.last_number += 1
        article = f"{prefix}-{counter.last_number:06d}"
        if not Part.objects.filter(Q(article=article) | Q(sku=article)).exists():
            counter.save(update_fields=["last_number"])
            return article


def _replace_codes(part: Part, rows: list[dict]) -> None:
    supplier_ids = {row["supplier_id"] for row in rows}
    locked = Supplier.objects.select_for_update().filter(pk__in=supplier_ids).order_by("pk")
    if len(list(locked)) != len(supplier_ids):
        raise invalid("vendor_codes", "Поставщик не найден.")
    seen = set()
    for row in rows:
        key = (row["supplier_id"], row["vendor_sku"])
        if key in seen or any(
            model.objects.filter(**row).exclude(part=part).exists()
            for model in (PartVendorCode, SupplierOffer)
        ):
            raise invalid("vendor_codes", f"Артикул поставщика «{key[1]}» уже используется.")
        seen.add(key)
    part.vendor_codes.all().delete()
    PartVendorCode.objects.bulk_create([PartVendorCode(part=part, **row) for row in rows])


def _resistor_cell(part: Part) -> StorageLocation:
    if not part.category_id or category_prefix(part.category) != "R":
        raise invalid("cell_by_resistance", "Выберите категорию резисторов.")
    # Параметр уже приведён к Ом в update_component. Корпус и допуск остаются в карточке.
    value = (
        part.parameters.filter(definition__code="sc_r", definition__unit="Ω")
        .values_list("number", flat=True)
        .first()
    )
    if value is None or value < 0:
        raise invalid("parameters", "Укажите неотрицательное сопротивление резистора.")
    ohms = format(value.normalize(), "f") if value else "0"
    cell = resolve_main_cell(code=f"R-{ohms}-OHM", prefix="")
    others = cell.part_set.exclude(pk=part.pk)
    matching = others.filter(parameters__definition__code="sc_r", parameters__number=value)
    if others.exclude(pk__in=matching.values("pk")).exists():
        raise invalid("cell_by_resistance", f"Ячейка {cell.code} уже занята другой номенклатурой.")
    return cell


def save_card(part: Part, card: dict | None) -> Part:
    """Сохраняем дополнительные поля в транзакции создания или изменения позиции."""
    if not card:
        return part
    if card.get("cell_by_resistance") and card.get("location_ids"):
        raise invalid("cell_by_resistance", "Выберите один способ назначения ячейки.")
    if "vendor_codes" in card:
        _replace_codes(part, card["vendor_codes"])
    if "location_ids" in card and not card.get("cell_by_resistance"):
        ids = set(card["location_ids"])
        locations = list(
            StorageLocation.objects.filter(pk__in=ids, kind__in=("cabinet", "shelf", "bin", "cell"))
        )
        if len(locations) != len(ids):
            raise invalid("location_ids", "Выберите существующее место хранения.")
        part.storage_locations.set(locations)
    data = dict(card.get("component", {}))
    if "manufacturer_name" in card:
        name = card["manufacturer_name"]
        data["manufacturer_id"] = ensure_manufacturer(name).pk if name else None
    if data:
        update_component(part_id=part.pk, data=data)
        part.refresh_from_db()
    if card.get("cell_by_resistance"):
        part.storage_locations.set([_resistor_cell(part)])
    return part


@transaction.atomic
def link_vendor_code(*, part_id: int, supplier_id: int, vendor_sku: str) -> PartVendorCode:
    """Добавляем один код, сохраняя остальные привязки, включая параллельные."""
    part = Part.objects.select_for_update().filter(pk=part_id, is_active=True).first()
    if not part:
        raise invalid("part", "Выберите активную позицию.")
    supplier = Supplier.objects.select_for_update().filter(pk=supplier_id, is_active=True).first()
    if not supplier:
        raise invalid("supplier_id", "Выберите активного поставщика.")
    code = vendor_sku.strip()
    if not code or len(code) > 128:
        raise invalid("vendor_sku", "Укажите артикул поставщика длиной до 128 символов.")
    for model in (PartVendorCode, SupplierOffer):
        other = (
            model.objects.filter(supplier=supplier, vendor_sku=code)
            .exclude(part=part)
            .select_related("part")
            .first()
        )
        if other:
            raise invalid(
                "vendor_sku",
                f"Артикул поставщика уже у позиции {other.part.article} — {other.part.name}.",
            )
    link, _ = PartVendorCode.objects.get_or_create(part=part, supplier=supplier, vendor_sku=code)
    return link
