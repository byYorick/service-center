import json
from hashlib import sha256

from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import OuterRef, QuerySet, Subquery

from apps.diagnostics.models import EntryKind
from apps.orders.models import OrderStatus, RepairOrder, StatusChange
from apps.quality.models import TestProtocol, TestTemplate


def current_templates() -> QuerySet[TestTemplate]:
    latest = TestTemplate.objects.filter(code=OuterRef("code")).order_by("-version")
    return TestTemplate.objects.filter(pk=Subquery(latest.values("pk")[:1]))


def latest_cycle(order: RepairOrder) -> StatusChange | None:
    return order.status_changes.filter(to_status=OrderStatus.QUALITY_CHECK).order_by("-pk").first()


def protocols_for(order: RepairOrder) -> QuerySet[TestProtocol]:
    return order.quality_protocols.select_related("author").prefetch_related("results")


def repair_digest(order: RepairOrder) -> str:
    snapshot = {
        "equipment": (
            order.equipment_model_id,
            order.equipment_revision_id,
            order.board_revision_id,
            order.fault_code_id,
        ),
        "diagnosis": order.diagnosis,
        "works": list(order.works.order_by("pk").values_list("pk", "work_type_id", "quantity")),
        "parts": list(order.parts.order_by("pk").values_list("pk", "lot_id", "quantity")),
        "journal": list(
            order.diagnostic_entries.exclude(kind=EntryKind.ADDENDUM)
            .order_by("revisions__pk")
            .values_list("revisions__pk", flat=True)
        ),
    }
    payload = json.dumps(snapshot, cls=DjangoJSONEncoder, sort_keys=True)
    return sha256(payload.encode()).hexdigest()
