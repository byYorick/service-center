from django.db.models import OuterRef, QuerySet, Subquery

from apps.diagnostics.models import DiagnosticRevision
from apps.orders.models import RepairOrder


def diagnostic_revisions(order: RepairOrder) -> QuerySet[DiagnosticRevision]:
    return (
        DiagnosticRevision.objects.filter(entry__order=order)
        .select_related("entry", "author", "part")
        .prefetch_related("measurements")
    )


def latest_revisions(order: RepairOrder) -> QuerySet[DiagnosticRevision]:
    latest = DiagnosticRevision.objects.filter(entry_id=OuterRef("entry_id")).order_by("-version")
    return diagnostic_revisions(order).filter(pk=Subquery(latest.values("id")[:1])).order_by("-id")
