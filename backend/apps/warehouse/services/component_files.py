from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Max, Sum

from apps.common.private_files import private_open, read_attachment
from apps.warehouse.models import Attachment, Part
from apps.warehouse.services.component_parameters import invalid

PART_QUOTA = 50 * 1024 * 1024
PART_FILE_COUNT = 100


def attachment_path(key: uuid.UUID) -> Path:
    return Path(settings.MEDIA_ROOT) / "private" / "components" / key.hex


def _save_attachment(
    *, part_id: int, user_id: int, name: str, mime_type: str, raw: bytes, key: uuid.UUID
) -> Attachment:
    part = Part.objects.select_for_update().get(pk=part_id)
    size = part.attachments.aggregate(total=Sum("size", default=0))["total"]
    if size + len(raw) > PART_QUOTA or part.attachments.count() >= PART_FILE_COUNT:
        raise invalid("file", "Лимит карточки — 100 файлов общим объёмом до 50 МиБ.")
    latest = part.attachments.filter(filename=name).aggregate(latest=Max("version"))["latest"]
    return Attachment.objects.create(
        part=part,
        uploaded_by_id=user_id,
        filename=name,
        storage_key=key,
        mime_type=mime_type,
        size=len(raw),
        sha256=hashlib.sha256(raw).hexdigest(),
        version=(latest or 0) + 1,
    )


def upload_attachment(*, part_id: int, user_id: int, upload: UploadedFile) -> Attachment:
    name, mime_type, raw = read_attachment(upload, error=invalid)
    key = uuid.uuid4()
    path = attachment_path(key)
    written = False
    try:
        with transaction.atomic():
            attachment = _save_attachment(
                part_id=part_id,
                user_id=user_id,
                name=name,
                mime_type=mime_type,
                raw=raw,
                key=key,
            )
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(path, "xb", opener=private_open) as target:
                written = True
                target.write(raw)
            return attachment
    except Exception:
        if written:
            path.unlink(missing_ok=True)
        raise
