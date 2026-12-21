from __future__ import annotations

from decimal import Decimal
from math import lcm
from urllib.parse import urlsplit

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.trade.models import Supplier, SupplierOffer
from apps.warehouse.models import PartVendorCode
from apps.warehouse.services.stock import positive_quantity


def procurement_error(detail: str, *, code: str = "procurement_conflict", status: int = 409):
    return BusinessRuleViolation(detail, code=code, rule="D03", status_code=status)


def round_quantity(quantity: Decimal, offer: SupplierOffer) -> Decimal:
    """Единица учёта имеет точность до тысячной; заказ кратен и упаковке, и шагу."""
    pack = int(offer.pack_size * 1000)
    multiple = int(offer.order_multiple * 1000)
    step = lcm(pack, multiple)
    required = int(max(quantity, offer.minimum_quantity) * 1000)
    return Decimal(((required + step - 1) // step) * step) / 1000


def is_fresh(offer: SupplierOffer) -> bool:
    return offer.valid_until >= timezone.localdate() and offer.supplier.is_active


def validate_offer(offer: SupplierOffer) -> None:
    if offer.observed_at > timezone.now():
        raise procurement_error("Дата проверки предложения находится в будущем.", status=400)
    if offer.valid_until < timezone.localtime(offer.observed_at).date():
        raise procurement_error("Срок предложения заканчивается до его проверки.", status=400)
    if offer.url and urlsplit(offer.url).scheme not in {"https", "http"}:
        raise procurement_error("Допустим адрес HTTP или HTTPS.", status=400)
    if not offer.supplier.is_active or not offer.part.is_active:
        raise procurement_error("Выберите активного поставщика и номенклатуру.", status=400)
    for name in ("pack_size", "minimum_quantity", "order_multiple"):
        positive_quantity(getattr(offer, name), field=name)
    if round_quantity(offer.minimum_quantity, offer) >= Decimal("1000000000"):
        raise procurement_error(
            "Упаковка и кратность вместе превышают допустимое количество заказа.", status=400
        )
    for name in ("unit_price", "delivery_cost", "available_quantity"):
        value = getattr(offer, name)
        if value is not None and value < 0:
            raise procurement_error(
                "Цена, доставка и остаток должны быть неотрицательными.", status=400
            )


@transaction.atomic
def save_offer(*, data: dict, offer_id: int | None = None) -> SupplierOffer:
    if offer_id is not None:
        offer = SupplierOffer.objects.select_for_update().get(pk=offer_id)
        keys = (
            "supplier",
            "part",
            "vendor_sku",
            "url",
            "unit_price",
            "delivery_cost",
            "currency",
            "pack_size",
            "minimum_quantity",
            "order_multiple",
            "available_quantity",
            "lead_days",
            "observed_at",
            "valid_until",
            "source",
        )
        data = {**{key: getattr(offer, key) for key in keys}, **data}
    else:
        offer = SupplierOffer()
    for field, value in data.items():
        setattr(offer, field, value)
    validate_offer(offer)
    Supplier.objects.select_for_update().get(pk=offer.supplier_id)
    if (
        PartVendorCode.objects.filter(supplier_id=offer.supplier_id, vendor_sku=offer.vendor_sku)
        .exclude(part_id=offer.part_id)
        .exists()
    ):
        raise procurement_error("Артикул поставщика связан с другой позицией.")
    try:
        with transaction.atomic():
            offer.save()
    except IntegrityError as exc:
        if (
            SupplierOffer.objects.filter(
                supplier=data["supplier"],
                vendor_sku=data["vendor_sku"],
            )
            .exclude(pk=offer_id)
            .exists()
        ):
            raise procurement_error("Артикул поставщика уже используется.") from exc
        raise
    return offer
