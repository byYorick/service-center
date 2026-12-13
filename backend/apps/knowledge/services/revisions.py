from django.db import transaction
from django.utils import timezone

from apps.common.exceptions import BusinessRuleViolation
from apps.knowledge.models import CaseState, RepairCase, RepairCaseRevision
from apps.knowledge.services.cases import anonymize_check


def conflict(message):
    return BusinessRuleViolation(message, code="case_revision_state", rule="D05", status_code=409)


@transaction.atomic
def create_draft(*, case, user, content):
    case = RepairCase.objects.select_for_update().get(pk=case.pk)
    latest = case.revisions.first()
    content["tags"] = sorted(
        {tag.strip().casefold() for tag in content.get("tags", []) if tag.strip()}
    )
    return RepairCaseRevision.objects.create(
        case=case, version=latest.version + 1 if latest else 1, author=user, **content
    )


@transaction.atomic
def change_state(*, revision, user, operation, confirmed_anonymized):
    case = (
        RepairCase.objects.select_for_update()
        .select_related("source_order")
        .get(pk=revision.case_id)
    )
    revision = case.revisions.get(pk=revision.pk)
    if operation == "review" and revision.state == CaseState.DRAFT:
        revision.state = CaseState.REVIEW
        revision.save(update_fields=("state",))
        return revision
    if (
        operation == "retire"
        and case.published_revision_id == revision.pk
        and revision.state == CaseState.PUBLISHED
    ):
        revision.state = CaseState.RETIRED
        revision.retired_at = timezone.now()
        revision.retired_by = user
        revision.save(update_fields=("state", "retired_at", "retired_by"))
        return revision
    if (
        operation != "publish"
        or revision.state != CaseState.REVIEW
        or (case.published_revision_id and revision.version <= case.published_revision.version)
    ):
        raise conflict("Действие недоступно для этой версии.")
    if not confirmed_anonymized:
        raise BusinessRuleViolation(
            "Подтвердите проверку текста и файлов на персональные данные.",
            code="case_confirmation_required",
            rule="D05",
        )
    anonymize_check(
        order=case.source_order,
        values=(
            revision.symptom,
            revision.cause,
            revision.action,
            revision.outcome,
            revision.source,
            *revision.tags,
            *(
                value
                for row in revision.files.values_list("filename", "source", "compatibility")
                for value in row
            ),
        ),
    )
    revision.state = CaseState.PUBLISHED
    revision.reviewer = user
    revision.published_at = timezone.now()
    revision.save(update_fields=("state", "reviewer", "published_at"))
    case.published_revision = revision
    case.save(update_fields=("published_revision",))
    return revision
