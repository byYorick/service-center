from django.db.models import Exists, OuterRef, Q, QuerySet, Subquery

from apps.diagnostics.models import (
    DiagnosticRevision,
    DiagnosticTemplate,
    EstimateChange,
    RepairApproval,
)
from apps.orders.models import RepairOrder


def diagnostic_revisions(order: RepairOrder) -> QuerySet[DiagnosticRevision]:
    return (
        DiagnosticRevision.objects.filter(entry__order=order)
        .select_related("entry", "author", "part", "template")
        .prefetch_related("measurements")
    )


def latest_revisions(order: RepairOrder) -> QuerySet[DiagnosticRevision]:
    latest = DiagnosticRevision.objects.filter(entry_id=OuterRef("entry_id")).order_by("-version")
    return diagnostic_revisions(order).filter(pk=Subquery(latest.values("id")[:1])).order_by("-id")


def templates_for(order: RepairOrder) -> QuerySet[DiagnosticTemplate]:
    latest = DiagnosticTemplate.objects.filter(code=OuterRef("code")).order_by("-version")
    kind = order.equipment_model.kind if order.equipment_model_id else order.device.kind
    return DiagnosticTemplate.objects.filter(
        Q(equipment_kind="") | Q(equipment_kind__iexact=kind),
        pk=Subquery(latest.values("pk")[:1]),
    )


def approval_history(order: RepairOrder) -> QuerySet[RepairApproval]:
    changes = EstimateChange.objects.filter(order=order, created_at__gt=OuterRef("created_at"))
    return order.approvals.annotate(outdated=Exists(changes))
