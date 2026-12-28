from __future__ import annotations

import uuid
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Sum

from apps.accounts.roles import ROLE_ADMIN, ROLE_TECHNICIAN
from apps.accounts.services.permissions import user_role
from apps.common.exceptions import BusinessRuleViolation
from apps.common.private_files import private_open, read_order_media
from apps.diagnostics.models import (
    AttachmentKind,
    CaptureSource,
    DiagnosticRevision,
    OrderAttachment,
)
from apps.diagnostics.services.journal import invalid
from apps.orders.models import OrderStatus
from apps.orders.services.orders import lock_editable_order

if TYPE_CHECKING:
    from django.core.files.uploadedfile import UploadedFile

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder, StatusChange
    from apps.quality.models import TestProtocol

ORDER_QUOTA = 200 * 1024 * 1024
ORDER_FILE_COUNT = 100
VIDEO_TYPES = {"video/webm", "video/mp4"}


def attachment_path(key: uuid.UUID) -> Path:
    return Path(settings.MEDIA_ROOT) / "private" / "orders" / key.hex


def latest_quality_cycle(order: RepairOrder) -> StatusChange | None:
    return order.status_changes.filter(to_status=OrderStatus.QUALITY_CHECK).order_by("-pk").first()


def bind_quality_attachments(*, order: RepairOrder, protocol: TestProtocol) -> None:
    order.technical_attachments.filter(
        kind=AttachmentKind.QUALITY,
        cycle_id=protocol.started_at_status_id,
        protocol__isnull=True,
    ).update(protocol=protocol)


def upload_attachment(
    *,
    order: RepairOrder,
    user: User,
    upload: UploadedFile,
    kind: str,
    revision_id: int | None,
    item_code: str = "",
    source: str = "",
) -> OrderAttachment:
    name, mime_type, raw = read_order_media(upload, error=invalid)
    if kind == AttachmentKind.INTAKE and not (
        mime_type.startswith("image/") or mime_type in VIDEO_TYPES
    ):
        raise invalid("file", "Для приёмки допустимы JPEG, PNG, WebM и MP4.")
    if kind == AttachmentKind.DOCUMENT and mime_type in VIDEO_TYPES:
        raise invalid("file", "Видео сохраняется как материал ремонта или испытаний.")
    if revision_id is not None and kind != AttachmentKind.DIAGNOSTIC:
        raise invalid("revision", "Версию записи можно указать только для материала диагностики.")
    if item_code and kind != AttachmentKind.QUALITY:
        raise invalid("item_code", "Код пункта указывается только для материала испытаний.")
    if source and source not in CaptureSource.values:
        raise invalid("source", "Укажите известный источник кадра.")
    if kind in {AttachmentKind.DIAGNOSTIC, AttachmentKind.REPAIR, AttachmentKind.QUALITY}:
        if not (user.is_superuser or user_role(user) in {ROLE_ADMIN, ROLE_TECHNICIAN}):
            raise BusinessRuleViolation(
                "Материалы ремонта и испытаний добавляет мастер или администратор.",
                code="attachment_kind_forbidden",
                rule="BR-40",
                status_code=403,
            )
    digest = sha256(raw).hexdigest()
    written = False
    try:
        with transaction.atomic():
            order = lock_editable_order(order=order, user=user)
            cycle = None
            protocol = None
            if kind == AttachmentKind.QUALITY:
                if order.status != OrderStatus.QUALITY_CHECK:
                    raise invalid("kind", "Материал испытаний загружается на контроле качества.")
                cycle = latest_quality_cycle(order)
                if cycle is None:
                    raise invalid("kind", "Переведите заказ на контроль качества.")
                protocol = order.quality_protocols.filter(started_at_status=cycle).first()
            if (
                revision_id is not None
                and not DiagnosticRevision.objects.filter(
                    pk=revision_id, entry__order=order
                ).exists()
            ):
                raise invalid("revision", "Выберите версию записи диагностики этого заказа.")
            latest = order.technical_attachments.filter(filename=name).order_by("-version").first()
            cycle_id = cycle.pk if cycle is not None else None
            if latest and (
                latest.sha256,
                latest.kind,
                latest.revision_id,
                latest.item_code,
                latest.source,
                latest.cycle_id,
            ) == (digest, kind, revision_id, item_code, source, cycle_id):
                attachment = latest
                path = attachment_path(attachment.storage_key)
                if path.is_file():
                    return attachment
            else:
                attachment = _register_file(
                    order=order,
                    user=user,
                    name=name,
                    mime_type=mime_type,
                    size=len(raw),
                    kind=kind,
                    revision_id=revision_id,
                    digest=digest,
                    version=latest.version + 1 if latest else 1,
                    source=source,
                    item_code=item_code,
                    cycle=cycle,
                    protocol=protocol,
                )
                path = attachment_path(attachment.storage_key)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(path, "xb", opener=private_open) as target:
                written = True
                target.write(raw)
            return attachment
    except Exception:
        if written:
            path.unlink(missing_ok=True)
        raise


def _register_file(
    *,
    order: RepairOrder,
    user: User,
    name: str,
    mime_type: str,
    size: int,
    kind: str,
    revision_id: int | None,
    digest: str,
    version: int,
    source: str,
    item_code: str,
    cycle: StatusChange | None,
    protocol: TestProtocol | None,
) -> OrderAttachment:
    quota = order.technical_attachments.aggregate(size=Sum("size", default=0), count=Count("pk"))
    if quota["size"] + size > ORDER_QUOTA or quota["count"] >= ORDER_FILE_COUNT:
        raise invalid("file", "Лимит заказа — 100 файлов общим объёмом до 200 МиБ.")
    return OrderAttachment.objects.create(
        order=order,
        revision_id=revision_id,
        protocol=protocol,
        cycle=cycle,
        kind=kind,
        source=source,
        item_code=item_code,
        filename=name,
        storage_key=uuid.uuid4(),
        mime_type=mime_type,
        size=size,
        sha256=digest,
        uploaded_by=user,
        version=version,
    )
