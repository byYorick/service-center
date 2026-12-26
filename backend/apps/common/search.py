from urllib.parse import urlencode

from django.db.models import Case, IntegerField, Q, Value, When

from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode
from apps.orders.selectors import device_label, orders_visible_to
from apps.warehouse.component_selectors import search_components
from apps.warehouse.models import Part, StorageLocation

LIMIT = 8


def _matches(queryset, term, *fields, order="pk"):
    substring = Q()
    exact = Q()
    for field in fields:
        substring |= Q(**{f"{field}__icontains": term})
        exact |= Q(**{f"{field}__iexact": term})
    return queryset.filter(substring).order_by(
        Case(When(exact, then=Value(0)), default=Value(1), output_field=IntegerField()),
        order,
        "pk",
    )[:LIMIT]


def search_orders(user, term):
    orders = _matches(
        orders_visible_to(user=user)
        .select_related(None)
        .select_related("device")
        .only("number", "device__kind", "device__brand", "device__model", "device__serial_number"),
        term,
        "number",
        "barcode",
        "device__serial_number",
        "equipment_model__name",
        "equipment_revision__code",
        "fault_code__code",
        "device__model",
        order="-accepted_at",
    )
    return [
        {
            "id": order.pk,
            "title": order.number,
            "detail": device_label(device=order.device),
            "url": f"/orders/{order.pk}",
        }
        for order in orders
    ]


def search_parts(term):
    queryset = search_components(Part.objects.filter(is_active=True), term)
    parts = queryset.only("sku", "name").order_by(
        Case(
            When(
                Q(sku__iexact=term) | Q(mpn__iexact=term) | Q(article__iexact=term), then=Value(0)
            ),
            default=Value(1),
            output_field=IntegerField(),
        ),
        "sku",
    )[:LIMIT]
    return [
        {
            "id": part.pk,
            "title": part.sku,
            "detail": part.name,
            "url": f"/parts?{urlencode({'identifier': part.sku})}",
        }
        for part in parts
    ]


def search_locations(term):
    return [
        {
            "id": row.pk,
            "title": row.code,
            "detail": f"{row.warehouse.name} / {row.name}",
            "url": f"/stock/locations/{row.pk}",
        }
        for row in _matches(
            StorageLocation.objects.filter(warehouse__is_active=True).select_related("warehouse"),
            term,
            "code",
            "barcode",
            "name",
            order="code",
        )
    ]


EQUIPMENT = (
    (EquipmentModel, "equipment-models", ("name", "manufacturer"), "name", "manufacturer"),
    (
        EquipmentRevision,
        "equipment-revisions",
        ("code", "hardware_revision", "firmware_revision"),
        "code",
        "hardware_revision",
    ),
    (BoardRevision, "board-revisions", ("pcb_code", "version"), "pcb_code", "version"),
    (FaultCode, "fault-codes", ("code", "description"), "code", "description"),
)


def search_equipment(term):
    groups = []
    for model, tab, fields, title, detail in EQUIPMENT:
        rows = _matches(model.objects.all(), term, *fields, order=title)
        groups.extend(
            {
                "id": row.pk,
                "title": getattr(row, title),
                "detail": getattr(row, detail),
                "url": f"/equipment?{urlencode({'tab': tab, 'search': getattr(row, title)})}",
            }
            for row in rows
        )
    return groups[:LIMIT]
