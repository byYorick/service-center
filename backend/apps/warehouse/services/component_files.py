from __future__ import annotations

import hashlib
import io
import os
import re
import unicodedata
import uuid
import warnings
from pathlib import Path

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Max, Sum
from PIL import Image, UnidentifiedImageError

from apps.warehouse.models import Attachment, Part
from apps.warehouse.services.component_parameters import invalid

FILE_LIMIT = 10 * 1024 * 1024
PART_QUOTA = 50 * 1024 * 1024
PART_FILE_COUNT = 100
EXTENSIONS = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}


def attachment_path(key: uuid.UUID) -> Path:
    return Path(settings.MEDIA_ROOT) / "private" / "components" / key.hex


def _safe_filename(name: str) -> str:
    name = unicodedata.normalize("NFC", name)
    if (
        len(name) > 180
        or name.startswith(".")
        or any(char in name for char in ("/", "\\", ":"))
        or any(unicodedata.category(char).startswith("C") for char in name)
    ):
        raise invalid("file", "Недопустимое имя файла.")
    return name


def _image_bytes(raw: bytes, mime_type: str) -> bytes:
    image_format = IMAGE_FORMATS[mime_type]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=[image_format]) as image:
                if image.width * image.height > 16_000_000 or getattr(image, "n_frames", 1) != 1:
                    raise invalid("file", "Допустимо одно изображение до 16 мегапикселей.")
                mode = "RGB" if image_format == "JPEG" else "RGBA"
                clean = image.convert(mode)
                clean.info.clear()
                with io.BytesIO() as output:
                    clean.save(output, format=image_format)
                    return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise invalid("file", "Не удалось прочитать изображение выбранного формата.") from exc


def _file_content(upload: UploadedFile) -> tuple[str, str, bytes]:
    name = _safe_filename(upload.name)
    mime_type = EXTENSIONS.get(Path(name).suffix.lower())
    if mime_type is None:
        raise invalid("file", "Допустимы PDF, JPEG и PNG.")
    if upload.size > FILE_LIMIT:
        raise invalid("file", "Максимальный размер одного файла — 10 МиБ.")
    raw = upload.read(FILE_LIMIT + 1)
    if not raw or len(raw) > FILE_LIMIT:
        raise invalid("file", "Допустим непустой файл до 10 МиБ.")
    if mime_type == "application/pdf":
        if not re.match(rb"%PDF-[12]\.\d(?:\r\n|\r|\n)", raw) or not raw.rstrip().endswith(
            b"%%EOF"
        ):
            raise invalid("file", "Файл не соответствует формату PDF.")
    else:
        raw = _image_bytes(raw, mime_type)
    if len(raw) > FILE_LIMIT:
        raise invalid("file", "После обработки файл превышает 10 МиБ.")
    return name, mime_type, raw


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
    name, mime_type, raw = _file_content(upload)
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
            with open(path, "xb", opener=_private_open) as target:
                written = True
                target.write(raw)
            return attachment
    except Exception:
        if written:
            path.unlink(missing_ok=True)
        raise


def _private_open(path: str, flags: int) -> int:
    return os.open(path, flags, mode=0o600)
