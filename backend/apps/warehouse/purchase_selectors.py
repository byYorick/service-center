from django.db.models import Case, Exists, OuterRef, Prefetch, Q, QuerySet, When

from apps.warehouse.component_selectors import filter_category, filter_parameter
from apps.warehouse.location_selectors import stock_at_locations
from apps.warehouse.models import (
    Part,
    PartMarking,
    PartParameterValue,
    PartVendorCode,
)
from apps.warehouse.services.components import identifier_key


def purchase_options(queryset: QuerySet, data: dict) -> QuerySet:
    """Приоритет у кода выбранного поставщика. Карточку выбирает сотрудник."""
    parts = queryset.filter(is_active=True)
    if category := data.get("category"):
        parts = filter_category(parts, category)
    if package := data.get("package"):
        parts = parts.filter(package__iexact=package)
    parts = filter_parameter(parts, data)
    term = data.get("q", "")
    supplier = data.get("supplier")
    codes = PartVendorCode.objects.filter(part_id=OuterRef("pk"))
    marks = PartMarking.objects.filter(part_id=OuterRef("pk"))
    if supplier:
        codes = codes.filter(supplier_id=supplier)
    if term:
        parts = parts.filter(
            Q(article__icontains=term)
            | Q(name__icontains=term)
            | Q(sku__icontains=term)
            | Q(mpn__icontains=term)
            | Q(manufacturer__name__icontains=term)
            | Q(package__icontains=term)
            | Exists(marks.filter(key__contains=identifier_key(term)))
            | Exists(codes.filter(vendor_sku__icontains=term))
        )
    exact = (
        Q(article__iexact=term)
        | Q(sku__iexact=term)
        | Q(mpn__iexact=term)
        | Exists(marks.filter(key=identifier_key(term)))
    )
    rank = (
        Case(
            When(Exists(codes.filter(vendor_sku__iexact=term)), then=0),
            When(exact, then=1),
            When(Exists(codes), then=2),
            default=3,
        )
        if term
        else Case(When(Exists(codes), then=0), default=1)
    )
    return parts.order_by(rank, "article", "pk").prefetch_related(
        "markings",
        Prefetch(
            "vendor_codes",
            queryset=PartVendorCode.objects.select_related("supplier").order_by("pk"),
        ),
        Prefetch("parameters", queryset=PartParameterValue.objects.select_related("definition")),
    )


def purchase_rows(parts: list[Part], *, show_stock: bool) -> list[dict]:
    stock = stock_at_locations(parts) if show_stock else {}
    return [
        {
            "part": p,
            "stock": stock[p.pk] if show_stock else None,
            "markings": [mark.text for mark in p.markings.all()],
            "vendor_codes": p.vendor_codes.all(),
            "parameters": p.parameters.all(),
        }
        for p in parts
    ]
