"""Создание PrintJob и синхронная отправка на принтер (BR-42)."""

from __future__ import annotations

import logging
from datetime import timedelta
from io import BytesIO
from typing import TYPE_CHECKING, Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from PIL import Image

from apps.common.exceptions import BusinessRuleViolation
from apps.printing.models import PART_LABEL, TEST_LABEL, LabelTemplate, PrintJob, PrintJobStatus
from apps.printing.services import barcode as barcode_service
from apps.printing.services import labels as label_service
from apps.printing.services import tspl as tspl_service

if TYPE_CHECKING:
    from apps.accounts.models import User

logger = logging.getLogger(__name__)


def _validate_copies(copies: int) -> int:
    if copies < 1:
        raise BusinessRuleViolation(
            "Число копий должно быть не меньше 1",
            code="invalid_copies",
            rule="",
            fields={"copies": ["Минимум 1"]},
        )
    if copies > 100:
        raise BusinessRuleViolation(
            "Слишком много копий",
            code="invalid_copies",
            rule="",
            fields={"copies": ["Максимум 100"]},
        )
    return copies


def _validate_template(template: str) -> str:
    if template not in LabelTemplate.values:
        raise BusinessRuleViolation(
            "Неизвестный шаблон этикетки",
            code="invalid_label_template",
            rule="",
            fields={"template": ["Неизвестный шаблон"]},
        )
    return template


def print_label(
    *,
    template: str,
    obj: Any,
    copies: int = 1,
    user: User | None = None,
) -> PrintJob:
    template = _validate_template(template)
    copies = _validate_copies(copies)
    expected_type = barcode_service.object_type_of(obj)
    if expected_type != template:
        raise BusinessRuleViolation(
            "Шаблон не соответствует типу объекта",
            code="template_object_mismatch",
            rule="",
            fields={"template": ["Несовпадение с объектом"]},
        )

    image = label_service.render(template=template, obj=obj)
    payload = tspl_service.build_job(image, copies)
    ref = barcode_service.object_ref(template=template, object_id=int(obj.pk))
    return _submit(template, ref, payload, copies, user, image=image)


def print_test_label(*, user: User) -> PrintJob:
    payload = tspl_service.build_job(label_service.render_test_label(), 1)
    return _submit(TEST_LABEL, "test:0", payload, 1, user)


def print_part_label(
    *, part_id: int, lines: list[dict], copies: int, device: str, user: User, media: str = "30x20"
) -> PrintJob:
    copies = _validate_copies(copies)
    image = label_service.render_part_label(lines, media)
    payload = tspl_service.build_job(image, copies)
    if (device or "") != tspl_service.configured_device():
        raise BusinessRuleViolation(
            "Принтер этикеток изменился. Обновите предпросмотр перед отправкой.",
            code="label_printer_changed",
            rule="",
            status_code=409,
        )
    return _submit(
        PART_LABEL,
        f"part:{part_id}",
        payload,
        copies,
        user,
        image=image,
        lines={"media": media, "lines": lines},
    )


def _png_bytes(image) -> bytes | None:
    if image is None:
        return None
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue() or None


def _finish_job(
    job: PrintJob, *, error: str | None, user: User | None, lines: dict | None
) -> PrintJob:
    if error:
        job.status = PrintJobStatus.FAILED
        job.error = error
        if lines is not None:
            job.part_lines = lines
        logger.info("print_job_failed job=%s error=%s", job.pk, error)
    else:
        job.status = PrintJobStatus.PRINTED
        job.error = ""
        job.part_lines = None
    if user is not None:
        job.user = user
    job.save(update_fields=["payload_size", "status", "error", "user", "part_lines", "updated_at"])
    return job


def _submit(
    template: str,
    ref: str,
    payload: bytes,
    copies: int,
    user: User | None,
    *,
    image=None,
    lines: dict | None = None,
) -> PrintJob:
    # Сначала фиксируем задание, затем пишем на устройство: откат транзакции
    # после успешной печати не должен стирать след операции (BR-42).
    with transaction.atomic():
        job = PrintJob.objects.create(
            snapshot=_png_bytes(image),
            template=template,
            object_ref=ref,
            payload_size=len(payload),
            copies=copies,
            status=PrintJobStatus.QUEUED,
            user=user,
            part_lines=lines,
        )
    error = tspl_service.send(payload)
    with transaction.atomic():
        locked = PrintJob.objects.select_for_update().get(pk=job.pk)
        locked.payload_size = len(payload)
        return _finish_job(locked, error=error, user=user, lines=lines)


def print_batch(
    *,
    items: list[tuple[str, Any, int]],
    user: User | None = None,
) -> list[PrintJob]:
    """Печать пачки: [(template, obj, copies), ...]."""
    jobs: list[PrintJob] = []
    for template, obj, copies in items:
        jobs.append(print_label(template=template, obj=obj, copies=copies, user=user))
    return jobs


def _retry_image(job: PrintJob) -> Image.Image:
    if job.snapshot:
        return Image.open(BytesIO(bytes(job.snapshot)))
    if job.template == PART_LABEL:
        # Задания до выбора формата хранили только строки на ленте 30 × 20.
        snapshot = job.part_lines
        if isinstance(snapshot, list):
            snapshot = {"lines": snapshot}
        return label_service.render_part_label(**snapshot)
    if job.template == TEST_LABEL:
        return label_service.render_test_label()
    template, object_id = barcode_service.parse_object_ref(job.object_ref)
    obj = barcode_service.load_by_ref(template=template, object_id=object_id)
    return label_service.render(template=job.template, obj=obj)


def _queued_retry_allowed(job: PrintJob) -> bool:
    timeout = float(getattr(settings, "LABEL_PRINTER_TIMEOUT", 5) or 5)
    stale_after = timedelta(seconds=max(timeout, 1) + 2)
    return job.status == PrintJobStatus.QUEUED and job.updated_at <= timezone.now() - stale_after


def retry_job(*, job: PrintJob, user: User | None = None) -> PrintJob:
    """Повтор неудачного задания с тем же содержимым (перерисовка по object_ref)."""
    with transaction.atomic():
        locked = PrintJob.objects.select_for_update().get(pk=job.pk)
        if locked.status != PrintJobStatus.FAILED and not _queued_retry_allowed(locked):
            raise BusinessRuleViolation(
                "Повторить можно только неудачную печать",
                code="print_job_not_failed",
                rule="BR-42",
                status_code=409,
            )
        locked.status = PrintJobStatus.QUEUED
        locked.error = ""
        locked.save(update_fields=["status", "error", "updated_at"])
        image = _retry_image(locked)
        copies = locked.copies
        job_id = locked.pk
    payload = tspl_service.build_job(image, copies)
    error = tspl_service.send(payload)
    with transaction.atomic():
        locked = PrintJob.objects.select_for_update().get(pk=job_id)
        locked.payload_size = len(payload)
        return _finish_job(locked, error=error, user=user, lines=None)
