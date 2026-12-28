from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import reduce
from operator import or_
from typing import TYPE_CHECKING

from django.db.models import (
    Case,
    DecimalField,
    Exists,
    ExpressionWrapper,
    F,
    OuterRef,
    Q,
    QuerySet,
    Subquery,
    Sum,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.accounts.roles import ROLE_TECHNICIAN
from apps.accounts.services.permissions import user_role
from apps.clients.models import WarehouseKind
from apps.finance.models import Payment, PaymentKind
from apps.orders.models import OrderPart, OrderStatus, OrderWork, RepairOrder, WorkType
from apps.warehouse.models import StorageLocation, StorageLocationKind

if TYPE_CHECKING:
    from apps.accounts.models import User

_ZERO = Value(Decimal("0.00"), output_field=DecimalField(max_digits=12, decimal_places=2))
_MONEY = DecimalField(max_digits=12, decimal_places=2)
_MONEY_QUANT = Decimal("0.01")

# Совпадает с dashboard «Заказов в работе» (reports/selectors/operational.py).
IN_PROGRESS_EXCLUDED_STATUSES = frozenset(
    {
        OrderStatus.ISSUED,
        OrderStatus.DECLINED,
        OrderStatus.IRREPARABLE,
    }
)


@dataclass(frozen=True, slots=True)
class OrderTotals:
    works_total: Decimal
    parts_total: Decimal
    loaner_total: Decimal
    discount: Decimal
    total: Decimal
    cost_total: Decimal
    margin: Decimal


@dataclass(frozen=True, slots=True)
class OrderMoney:
    """Суммы оплат и долга по заказу (BR-19)."""

    total: Decimal
    paid: Decimal
    deposit_applied: Decimal
    debt: Decimal


def list_work_types(*, include_inactive: bool = False) -> QuerySet[WorkType]:
    qs = WorkType.objects.all()
    if not include_inactive:
        qs = qs.filter(is_active=True)
    return qs.order_by("category", "name")


def intake_locations(*, search: str = "") -> QuerySet[StorageLocation]:
    locations = StorageLocation.objects.filter(
        warehouse__kind=WarehouseKind.SERVICE_MAIN,
        warehouse__is_active=True,
        kind__in=(StorageLocationKind.SHELF, StorageLocationKind.CELL),
    )
    if search:
        locations = locations.filter(Q(code__icontains=search) | Q(name__icontains=search))
    return locations


def orders_visible_to(*, user: User) -> QuerySet[RepairOrder]:
    """Мастер видит только свои заказы (BR-40); остальные роли — все."""
    qs = RepairOrder.objects.select_related(
        "client",
        "device",
        "equipment_model",
        "equipment_revision",
        "board_revision",
        "fault_code",
        "device_location",
        "receptionist",
        "technician",
        "warranty_of",
    )
    if user_role(user) == ROLE_TECHNICIAN:
        return qs.filter(technician=user)
    return qs


def get_order_for_user(*, order_id: int, user: User) -> RepairOrder | None:
    return orders_visible_to(user=user).filter(pk=order_id).first()


def priority_queue(qs):
    now = timezone.now()
    urgent = Q(promised_at__lt=now) | Q(callback_on__lte=timezone.localdate(now))
    return qs.order_by(
        Case(When(urgent, then=Value(0)), default=Value(1)),
        F("promised_at").asc(nulls_last=True),
        "pk",
    )


def is_overdue(*, order: RepairOrder, now=None) -> bool:
    """Просрочен: promised_at < now и статус не issued."""
    if order.promised_at is None:
        return False
    if order.status == OrderStatus.ISSUED:
        return False
    moment = now if now is not None else timezone.now()
    return order.promised_at < moment


def device_label(*, device) -> str:
    parts = [device.kind, device.brand, device.model, device.serial_number]
    return " ".join(p for p in parts if p).strip() or f"Device #{device.pk}"


def works_total(*, order: RepairOrder) -> Decimal:
    """Σ(quantity * price − discount) по работам."""
    line = ExpressionWrapper(
        F("quantity") * F("price") - F("discount"),
        output_field=_MONEY,
    )
    total = (
        OrderWork.objects.filter(order=order)
        .annotate(line_total=line)
        .aggregate(total=Coalesce(Sum("line_total"), _ZERO))["total"]
    )
    return total if isinstance(total, Decimal) else Decimal(str(total))


def parts_total(*, order: RepairOrder) -> Decimal:
    """Σ(quantity * price) по своим запчастям (давальческие с price=0 не влияют, BR-11/18)."""
    line = ExpressionWrapper(F("quantity") * F("price"), output_field=_MONEY)
    total = (
        OrderPart.objects.filter(order=order, is_consignment=False)
        .annotate(line_total=line)
        .aggregate(total=Coalesce(Sum("line_total"), _ZERO))["total"]
    )
    return total if isinstance(total, Decimal) else Decimal(str(total))


def cost_total(*, order: RepairOrder) -> Decimal:
    line = ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=_MONEY)
    total = (
        OrderPart.objects.filter(order=order)
        .annotate(line_cost=line)
        .aggregate(total=Coalesce(Sum("line_cost"), _ZERO))["total"]
    )
    return total if isinstance(total, Decimal) else Decimal(str(total))


def loaner_total(*, order: RepairOrder) -> Decimal:
    """Σ exchange_price единиц по исходам exchanged (BR-18)."""
    from apps.loaners.models import LoanerIssue, LoanerResolution

    total = LoanerIssue.objects.filter(
        order=order,
        resolution=LoanerResolution.EXCHANGED,
    ).aggregate(total=Coalesce(Sum("item__exchange_price"), _ZERO))["total"]
    return total if isinstance(total, Decimal) else Decimal(str(total))


def calculate_order_total(
    *, works: Decimal, parts: Decimal, loaners: Decimal, discount: Decimal
) -> Decimal:
    # BR-18: округляем итог до точности платежа, сохраняя точность строк.
    return (works + parts + loaners - discount).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)


def order_totals(*, order: RepairOrder) -> OrderTotals:
    """Суммы заказа на бэкенде (BR-18). Агрегации в БД, не в Python (AR-11)."""
    w_total = works_total(order=order)
    p_total = parts_total(order=order)
    l_total = loaner_total(order=order)
    discount = order.discount
    # BR-18: работы + свои запчасти + обмен подмены − скидка.
    total = calculate_order_total(works=w_total, parts=p_total, loaners=l_total, discount=discount)
    c_total = cost_total(order=order).quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    # Итоги разделов и PDF должны складываться в ту же сумму, что и платёж.
    billed_works = w_total.quantize(_MONEY_QUANT, rounding=ROUND_HALF_UP)
    return OrderTotals(
        works_total=billed_works,
        parts_total=total + discount - l_total - billed_works,
        loaner_total=l_total,
        discount=discount,
        total=total,
        cost_total=c_total,
        margin=total - c_total,
    )


def _payment_sum(*, order: RepairOrder, kinds: tuple[str, ...]) -> Decimal:
    total = Payment.objects.filter(order=order, kind__in=kinds).aggregate(
        total=Coalesce(Sum("amount"), _ZERO)
    )["total"]
    return total if isinstance(total, Decimal) else Decimal(str(total))


def order_paid(*, order: RepairOrder) -> Decimal:
    """Принятые оплаты минус возвраты (без зачёта залога)."""
    incoming = _payment_sum(
        order=order,
        kinds=(PaymentKind.ADVANCE, PaymentKind.FINAL),
    )
    refunds = _payment_sum(order=order, kinds=(PaymentKind.REFUND,))
    return incoming - refunds


def order_deposit_applied(*, order: RepairOrder) -> Decimal:
    return _payment_sum(order=order, kinds=(PaymentKind.DEPOSIT_APPLIED,))


def order_debt(*, order: RepairOrder) -> Decimal:
    """Долг = сумма заказа − оплаты − зачтённые залоги (BR-19)."""
    total = order_totals(order=order).total
    return total - order_paid(order=order) - order_deposit_applied(order=order)


def order_money(*, order: RepairOrder, totals: OrderTotals | None = None) -> OrderMoney:
    totals = totals or order_totals(order=order)
    paid = order_paid(order=order)
    deposit = order_deposit_applied(order=order)
    return OrderMoney(
        total=totals.total,
        paid=paid,
        deposit_applied=deposit,
        debt=totals.total - paid - deposit,
    )


def orders_for_board(*, user: User) -> QuerySet[RepairOrder]:
    from apps.orders.services.review import timed

    # Доска выводит все заказы. Не загружаем тексты карточек и связи для детализации.
    return timed(
        orders_visible_to(user=user)
        .select_related(None)
        .select_related("client", "technician")
        .only(
            "accepted_at",
            "closed_at",
            "next_action",
            "callback_on",
            "receptionist__full_name",
            "receptionist__username",
            "technician__username",
            "number",
            "status",
            "promised_at",
            "urgency",
            "client__name",
            "technician__full_name",
        )
    )


def orders_for_list(qs: QuerySet[RepairOrder]) -> QuerySet[RepairOrder]:
    rows = (
        qs.select_related(None)
        .select_related("client", "device", "equipment_revision", "technician")
        .only(
            "number",
            "status",
            "client__name",
            "device__kind",
            "device__brand",
            "device__model",
            "device__serial_number",
            "equipment_revision__code",
            "technician__full_name",
            "receptionist__full_name",
            "receptionist__username",
            "technician__username",
            "next_action",
            "callback_on",
            "accepted_at",
            "promised_at",
            "closed_at",
            "urgency",
            "barcode",
            "discount",
        )
    )
    from apps.orders.services.review import timed

    return timed(annotate_list_totals(rows))


def annotate_list_totals(qs: QuerySet[RepairOrder]) -> QuerySet[RepairOrder]:
    """Аннотация total/paid/debt для списка (BR-18/19), без декартова произведения."""
    from apps.loaners.models import LoanerIssue, LoanerResolution

    works_sq = (
        OrderWork.objects.filter(order_id=OuterRef("pk"))
        .annotate(
            line_total=ExpressionWrapper(
                F("quantity") * F("price") - F("discount"),
                output_field=_MONEY,
            )
        )
        .values("order_id")
        .annotate(s=Coalesce(Sum("line_total"), _ZERO))
        .values("s")[:1]
    )
    parts_sq = (
        OrderPart.objects.filter(order_id=OuterRef("pk"), is_consignment=False)
        .annotate(line_total=ExpressionWrapper(F("quantity") * F("price"), output_field=_MONEY))
        .values("order_id")
        .annotate(s=Coalesce(Sum("line_total"), _ZERO))
        .values("s")[:1]
    )
    loaner_sq = (
        LoanerIssue.objects.filter(order_id=OuterRef("pk"), resolution=LoanerResolution.EXCHANGED)
        .values("order_id")
        .annotate(s=Sum("item__exchange_price"))
        .values("s")[:1]
    )
    paid_in_sq = (
        Payment.objects.filter(
            order_id=OuterRef("pk"),
            kind__in=(PaymentKind.ADVANCE, PaymentKind.FINAL),
        )
        .values("order_id")
        .annotate(s=Coalesce(Sum("amount"), _ZERO))
        .values("s")[:1]
    )
    refund_sq = (
        Payment.objects.filter(order_id=OuterRef("pk"), kind=PaymentKind.REFUND)
        .values("order_id")
        .annotate(s=Coalesce(Sum("amount"), _ZERO))
        .values("s")[:1]
    )
    deposit_sq = (
        Payment.objects.filter(order_id=OuterRef("pk"), kind=PaymentKind.DEPOSIT_APPLIED)
        .values("order_id")
        .annotate(s=Coalesce(Sum("amount"), _ZERO))
        .values("s")[:1]
    )
    return qs.annotate(
        _works_total=Coalesce(Subquery(works_sq, output_field=_MONEY), _ZERO),
        _parts_total=Coalesce(Subquery(parts_sq, output_field=_MONEY), _ZERO),
        _loaner_total=Coalesce(Subquery(loaner_sq, output_field=_MONEY), _ZERO),
        _paid_in=Coalesce(Subquery(paid_in_sq, output_field=_MONEY), _ZERO),
        _refunds=Coalesce(Subquery(refund_sq, output_field=_MONEY), _ZERO),
        _deposit_applied=Coalesce(Subquery(deposit_sq, output_field=_MONEY), _ZERO),
    )


def status_history(*, order: RepairOrder) -> QuerySet:
    return order.status_changes.select_related("user").order_by("created_at", "id")


def match_order_term(
    qs: QuerySet[RepairOrder], *, term: str, fields: tuple[str, ...]
) -> QuerySet[RepairOrder]:
    from apps.diagnostics.models import DiagnosticRevision

    criteria = reduce(
        or_,
        (
            Q(**{f"{field}__icontains": term})
            for field in fields
            if not field.startswith("diagnostic_entries__")
        ),
    )
    revisions = DiagnosticRevision.objects.filter(entry__order_id=OuterRef("pk")).filter(
        Q(text__icontains=term) | Q(part__article__icontains=term)
    )
    return qs.filter(criteria | Exists(revisions))


def search_orders(
    *,
    user: User,
    query: str = "",
    status: str | None = None,
    technician_id: int | None = None,
    client_id: int | None = None,
) -> QuerySet[RepairOrder]:
    qs = orders_visible_to(user=user)
    if status:
        qs = qs.filter(status=status)
    if technician_id is not None:
        qs = qs.filter(technician_id=technician_id)
    if client_id is not None:
        qs = qs.filter(client_id=client_id)
    term = (query or "").strip()
    if term:
        qs = qs.filter(
            Q(number__icontains=term)
            | Q(client__name__icontains=term)
            | Q(client__phone__icontains=term)
            | Q(device__serial_number__icontains=term)
            | Q(barcode__icontains=term)
        )
    return qs


def orders_detail_queryset(*, user: User) -> QuerySet[RepairOrder]:
    return orders_visible_to(user=user).prefetch_related(
        "works__work_type",
        "works__performer",
        "parts__lot__part",
        "parts__warehouse",
    )
