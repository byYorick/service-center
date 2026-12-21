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


def next_article(category: PartCategory | None) -> str:
    if not category:
        raise invalid("category_id", "Выберите категорию для присвоения артикула.")
    while not category.prefix and category.parent_id:
        category = category.parent
    prefix = category.prefix or f"P{category.pk}"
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


def save_card(part: Part, card: dict | None) -> Part:
    """Сохраняем дополнительные поля в транзакции создания или изменения позиции."""
    if not card:
        return part
    if "vendor_codes" in card:
        _replace_codes(part, card["vendor_codes"])
    if "location_ids" in card:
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
    return part
