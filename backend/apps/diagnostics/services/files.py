from __future__ import annotations

import uuid
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Sum

from apps.common.private_files import private_open, read_attachment
from apps.diagnostics.models import AttachmentKind, DiagnosticRevision, OrderAttachment
from apps.diagnostics.services.journal import invalid
from apps.orders.services.orders import lock_editable_order

if TYPE_CHECKING:
    from django.core.files.uploadedfile import UploadedFile

    from apps.accounts.models import User
    from apps.orders.models import RepairOrder

ORDER_QUOTA = 50 * 1024 * 1024
ORDER_FILE_COUNT = 100


def attachment_path(key: uuid.UUID) -> Path:
    return Path(settings.MEDIA_ROOT) / "private" / "orders" / key.hex


def upload_attachment(
    *,
    order: RepairOrder,
    user: User,
    upload: UploadedFile,
    kind: str,
    revision_id: int | None,
) -> OrderAttachment:
    name, mime_type, raw = read_attachment(upload, error=invalid)
    if kind == AttachmentKind.INTAKE and not mime_type.startswith("image/"):
        raise invalid("file", "Для фото приёмки допустимы JPEG и PNG.")
    digest = sha256(raw).hexdigest()
    written = False
    try:
        with transaction.atomic():
            order = lock_editable_order(order=order, user=user)
            if revision_id is not None and (
                kind != AttachmentKind.DIAGNOSTIC
                or not DiagnosticRevision.objects.filter(
                    pk=revision_id, entry__order=order
                ).exists()
            ):
                raise invalid("revision", "Выберите версию записи диагностики этого заказа.")
            latest = order.technical_attachments.filter(filename=name).order_by("-version").first()
            if latest and (latest.sha256, latest.kind, latest.revision_id) == (
                digest,
                kind,
                revision_id,
            ):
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
) -> OrderAttachment:
    quota = order.technical_attachments.aggregate(size=Sum("size", default=0), count=Count("pk"))
    if quota["size"] + size > ORDER_QUOTA or quota["count"] >= ORDER_FILE_COUNT:
        raise invalid("file", "Лимит заказа — 100 файлов общим объёмом до 50 МиБ.")
    return OrderAttachment.objects.create(
        order=order,
        revision_id=revision_id,
        kind=kind,
        filename=name,
        storage_key=uuid.uuid4(),
        mime_type=mime_type,
        size=size,
        sha256=digest,
        uploaded_by=user,
        version=version,
    )
