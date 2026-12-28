from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.diagnostics.models import EstimateChange, RepairApproval
from apps.diagnostics.selectors import approval_history
from apps.orders.models import RemovedComponent, StatusChange
from apps.orders.services.orders import lock_editable_order
from apps.orders.services.requirements import order_reservations
from apps.trade.models import PurchaseRequestItem, PurchaseRequestStatus
from apps.trade.supply_selectors import with_receipt_totals
from apps.warehouse.permissions import user_can_view_cost

LIMITS = {
    "accepted": 24,
    "diagnostics": 48,
    "approval": 48,
    "awaiting_parts": 168,
    "in_repair": 72,
    "quality_check": 24,
    "ready": 72,
}


def timed(qs):
    entered = StatusChange.objects.filter(
        order_id=OuterRef("pk"), to_status=OuterRef("status")
    ).order_by("-created_at", "-pk")
    return qs.select_related("receptionist").annotate(
        stage_start=Coalesce(Subquery(entered.values("created_at")[:1]), "accepted_at")
    )


def focus(qs, value):
    from django.db.models import F

    qs = qs.filter(closed_at__isnull=True)
    if value == "today":
        return qs.filter(promised_at__date=timezone.localdate())
    if value == "call":
        return qs.filter(callback_on__lte=timezone.localdate())
    if value == "waiting":
        latest = RepairApproval.objects.filter(order_id=OuterRef("pk")).order_by("-id")
        return (
            qs.annotate(
                last_answer=Subquery(latest.values("decision")[:1]),
                asked=Subquery(latest.values("created_at")[:1]),
            )
            .filter(last_answer="requested")
            .exclude(
                Exists(
                    EstimateChange.objects.filter(
                        order_id=OuterRef("pk"), created_at__gt=OuterRef("asked")
                    )
                )
            )
        )
    if value == "supply":
        lines = PurchaseRequestItem.objects.filter(
            requirement__order_id=OuterRef("pk"),
            requirement__cancelled_at__isnull=True,
            request__status=PurchaseRequestStatus.CONFIRMED,
            request__expected_on__lt=timezone.localdate(),
        )
        return qs.filter(Exists(with_receipt_totals(lines).filter(received__lt=F("quantity"))))
    if value == "stage":
        clause = Q(pk__in=[])
        for status, hours in LIMITS.items():
            clause |= Q(status=status, stage_start__lt=timezone.now() - timedelta(hours=hours))
        return qs.filter(clause)
    return qs


def timing(order):
    start = getattr(order, "stage_start", order.accepted_at)
    limit = LIMITS.get(order.status) if not order.closed_at else None
    age = max(0, (timezone.now() - start).total_seconds()) if limit else 0
    owner = order.technician or order.receptionist
    return dict(
        hours=int(age // 3600),
        limit=limit,
        late=bool(limit and age > limit * 3600),
        owner=(owner.full_name or owner.username) if owner else "",
        action=order.next_action,
        callback=order.callback_on,
        callback_due=bool(
            not order.closed_at and order.callback_on and order.callback_on <= timezone.localdate()
        ),
    )


@transaction.atomic
def follow(order, user, **data):
    order = lock_editable_order(order=order, user=user)
    order.callback_on = data["callback_on"]
    order.next_action = data["next_action"]
    if order.callback_on and not order.next_action:
        raise BusinessRuleViolation("Укажите следующее действие.", code="empty_followup", rule="")
    order.save(update_fields=["callback_on", "next_action", "updated_at"])


@transaction.atomic
def record_removed(order, user, **data):
    order = lock_editable_order(order=order, user=user)
    if data["fate"] == RemovedComponent.Fate.TRANSFER and not data.get("basis"):
        raise BusinessRuleViolation(
            "Укажите документ передачи.", code="missing_transfer", rule="BR-06"
        )
    return RemovedComponent.objects.create(order=order, author=user, **data)


def trace(order, can_cost):
    result = []
    rows = order.parts.select_related("lot__part")
    if can_cost:
        rows = rows.select_related("lot__purchase_item__purchase__supplier")
    for row in rows:
        item = getattr(row.lot, "purchase_item", None) if can_cost else None
        result.append(
            dict(
                order=order.pk,
                number=order.number,
                part_id=row.lot.part_id,
                part=row.lot.part.name,
                lot=row.lot_id,
                quantity=str(row.quantity),
                owner=row.is_consignment,
                supplier=item.purchase.supplier.name if item else None,
                purchase=item.purchase_id if item else None,
            )
        )
    return result


def review(order, user):
    rows = []
    for r in order_reservations(order).select_related("lot__part", "location"):
        rows.append(
            dict(
                part=r.lot.part.name,
                lot=r.lot_id,
                cell=r.location.code,
                owner=bool(r.owner_id),
                **{
                    key: str(getattr(r, key))
                    for key in (
                        "reserved",
                        "issued",
                        "used",
                        "returned",
                        "scrapped",
                        "released",
                        "quantity",
                    )
                },
            )
        )
    plan = [
        dict(name=n.part.name, quantity=str(n.quantity), part=n.part_id)
        for n in order.part_requirements.filter(cancelled_at=None).select_related("part")
    ]
    can_cost = user_can_view_cost(user)
    installed = trace(order, can_cost)
    from decimal import Decimal

    differences = {}
    for need in plan:
        key = need["part"]
        differences.setdefault(key, [need["name"], Decimal(0)])
        differences[key][1] += Decimal(need["quantity"])
    for item in installed:
        key = item["part_id"]
        differences.setdefault(key, [item["part"], Decimal(0)])
        differences[key][1] -= Decimal(item["quantity"])
    gaps = [
        f"{name} · {'не установлено' if diff > 0 else 'сверх плана'} {abs(diff)}"
        for name, diff in differences.values()
        if diff
    ]

    quote = approval_history(order).first()
    message = ""
    if (
        quote
        and quote.decision == "requested"
        and not quote.outdated
        and quote.amount == order.estimate
        and quote.amount is not None
    ):
        message = (
            f"Заказ №{order.number}. Смета №{quote.pk} от "
            f"{timezone.localdate(quote.created_at):%d.%m.%Y}. "
            f"Стоимость ремонта {quote.amount:.2f} ₽. "
            "Подтвердите стоимость или сообщите об отказе, указав номер сметы."
        )
    original = []
    if order.warranty_of_id:
        from apps.orders.selectors import get_order_for_user

        previous = get_order_for_user(user=user, order_id=order.warranty_of_id)
        if previous:
            original = trace(previous, can_cost)
    return dict(
        next_action=order.next_action,
        callback_on=order.callback_on,
        message=message,
        plan=plan,
        rows=rows,
        gaps=gaps,
        installed=installed,
        original=original,
        removed=list(
            order.removed_components.order_by("pk").values(
                "id", "name", "quantity", "fate", "basis"
            )
        ),
    )
