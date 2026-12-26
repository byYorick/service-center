from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from apps.trade.models import SupplierOffer
from apps.trade.services.offers import is_fresh, round_quantity

MONEY = Decimal("0.01")


def _quote(offer, required):
    amount = round_quantity(required, offer)
    fresh = is_fresh(offer)
    availability = "unknown"
    if fresh and offer.available_quantity is not None:
        availability = "enough" if offer.available_quantity >= amount else "shortfall"
    return {
        "part": offer.part_id,
        "part_article": offer.part.article,
        "part_name": offer.part.name,
        "required": required,
        "unit": offer.part.unit,
        "offer": offer.pk,
        "vendor_sku": offer.vendor_sku,
        "quantity": amount,
        "goods_total": (amount * offer.unit_price).quantize(MONEY, ROUND_HALF_UP),
        "availability": availability,
        "fresh": fresh,
        "delivery_cost": offer.delivery_cost,
        "lead_days": offer.lead_days,
    }


def _quality(line):
    return (
        not line["fresh"],
        {"enough": 0, "unknown": 1, "shortfall": 2}[line["availability"]],
        line["goods_total"],
        line["lead_days"] is None,
        line["lead_days"] or 0,
        line["offer"],
    )


def compare_baskets(requested):
    quantities = {row["part"]: row["quantity"] for row in requested}
    grouped = defaultdict(dict)
    offers = SupplierOffer.objects.filter(
        part_id__in=quantities,
        supplier__is_active=True,
        part__is_active=True,
    ).select_related("part", "supplier")
    for offer in offers:
        basket = grouped[(offer.supplier_id, offer.supplier.name, offer.currency)]
        line = _quote(offer, quantities[offer.part_id])
        previous = basket.get(offer.part_id)
        if previous is None or _quality(line) < _quality(previous):
            basket[offer.part_id] = line

    result = []
    for (supplier, name, currency), basket in grouped.items():
        lines = list(basket.values())
        shipping = {line["delivery_cost"] for line in lines}
        delivery = next(iter(shipping)) if len(shipping) == 1 else None
        subtotal = sum((line["goods_total"] for line in lines), Decimal("0.00"))
        missing = [part for part in quantities if part not in basket]
        risk = any(not line["fresh"] or line["availability"] != "enough" for line in lines)
        result.append(
            {
                "supplier": supplier,
                "supplier_name": name,
                "currency": currency,
                "lines": sorted(lines, key=lambda line: line["part_article"]),
                "missing": missing,
                "goods_total": subtotal,
                "delivery_cost": delivery,
                "total": subtotal + delivery if delivery is not None and not missing else None,
                "lead_days": max(line["lead_days"] for line in lines)
                if all(line["lead_days"] is not None for line in lines)
                else None,
                "at_risk": risk or bool(missing),
            }
        )
    return sorted(
        result,
        key=lambda row: (
            row["currency"],
            row["at_risk"],
            row["total"] is None,
            row["total"] if row["total"] is not None else row["goods_total"],
            row["supplier"],
        ),
    )
