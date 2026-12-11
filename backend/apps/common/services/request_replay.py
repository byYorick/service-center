from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from django.db import transaction

from apps.common.exceptions import BusinessRuleViolation
from apps.common.models import RequestReplay


@dataclass(frozen=True)
class OperationResult:
    status_code: int
    body: Any
    location: str = ""


@transaction.atomic
def perform_once(
    *,
    user_id: int,
    key_digest: str,
    request_digest: str,
    access_digest: str,
    execute: Callable[[], OperationResult],
    check_access: Callable[[], object],
) -> OperationResult:
    # Конкурирующий INSERT ждёт завершения первой транзакции на уникальном ключе.
    entry, created = RequestReplay.objects.get_or_create(
        user_id=user_id,
        key_digest=key_digest,
        defaults={"request_digest": request_digest, "access_digest": access_digest},
    )
    if not created:
        check_access()
        if entry.access_digest != access_digest:
            raise BusinessRuleViolation(
                "Права изменились. Проверьте состояние операции перед повтором.",
                code="idempotency_access_changed",
                rule="",
                status_code=409,
            )
        if entry.request_digest != request_digest:
            raise BusinessRuleViolation(
                "Этот ключ уже использован для другого запроса.",
                code="idempotency_conflict",
                rule="",
                status_code=409,
            )
        return OperationResult(entry.status_code, entry.body, entry.location)

    result = execute()
    if not 200 <= result.status_code < 300:
        transaction.set_rollback(True)
        return result
    entry.status_code = result.status_code
    entry.body = result.body
    entry.location = result.location
    entry.save(update_fields=["status_code", "body", "location"])
    return result
