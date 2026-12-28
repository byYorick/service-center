from __future__ import annotations

import io
import os
import re
import unicodedata
import warnings
from collections.abc import Callable
from pathlib import Path

from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError

from apps.common.exceptions import BusinessRuleViolation

FileError = Callable[[str, str], BusinessRuleViolation]

FILE_LIMIT = 10 * 1024 * 1024
VIDEO_LIMIT = 40 * 1024 * 1024
EXTENSIONS = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
VIDEO_EXTENSIONS = {
    ".webm": "video/webm",
    ".mp4": "video/mp4",
}
IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}


def _safe_filename(name: str, error: FileError) -> str:
    name = unicodedata.normalize("NFC", name)
    if (
        len(name) > 180
        or name.startswith(".")
        or any(char in name for char in ("/", "\\", ":"))
        or any(unicodedata.category(char).startswith("C") for char in name)
    ):
        raise error("file", "Недопустимое имя файла.")
    return name


def _image_bytes(raw: bytes, mime_type: str, error: FileError) -> bytes:
    image_format = IMAGE_FORMATS[mime_type]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=[image_format]) as image:
                if image.width * image.height > 16_000_000 or getattr(image, "n_frames", 1) != 1:
                    raise error("file", "Допустимо одно изображение до 16 мегапикселей.")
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
        raise error("file", "Не удалось прочитать изображение выбранного формата.") from exc


def read_attachment(upload: UploadedFile, *, error: FileError) -> tuple[str, str, bytes]:
    name = _safe_filename(upload.name, error)
    mime_type = EXTENSIONS.get(Path(name).suffix.lower())
    if mime_type is None:
        raise error("file", "Допустимы PDF, JPEG и PNG.")
    if upload.size > FILE_LIMIT:
        raise error("file", "Максимальный размер одного файла — 10 МиБ.")
    raw = upload.read(FILE_LIMIT + 1)
    if not raw or len(raw) > FILE_LIMIT:
        raise error("file", "Допустим непустой файл до 10 МиБ.")
    if mime_type == "application/pdf":
        if not re.match(rb"%PDF-[12]\.\d(?:\r\n|\r|\n)", raw) or not raw.rstrip().endswith(
            b"%%EOF"
        ):
            raise error("file", "Файл не соответствует формату PDF.")
    else:
        raw = _image_bytes(raw, mime_type, error)
    if len(raw) > FILE_LIMIT:
        raise error("file", "После обработки файл превышает 10 МиБ.")
    return name, mime_type, raw


def private_open(path: str, flags: int) -> int:
    return os.open(path, flags, mode=0o600)


def _video_bytes(raw: bytes, mime_type: str, error: FileError) -> bytes:
    if mime_type == "video/webm":
        if not raw.startswith(b"\x1a\x45\xdf\xa3") or b"webm" not in raw[:64]:
            raise error("file", "Файл не соответствует формату WebM.")
        return raw
    if len(raw) < 12 or raw[4:8] != b"ftyp" or (b"moov" not in raw and b"mdat" not in raw):
        raise error("file", "Файл не соответствует формату MP4.")
    return raw


def read_order_media(upload: UploadedFile, *, error: FileError) -> tuple[str, str, bytes]:
    name = _safe_filename(upload.name, error)
    suffix = Path(name).suffix.lower()
    if suffix in VIDEO_EXTENSIONS:
        mime_type = VIDEO_EXTENSIONS[suffix]
        if upload.size > VIDEO_LIMIT:
            raise error("file", "Максимальный размер видео — 40 МиБ.")
        raw = upload.read(VIDEO_LIMIT + 1)
        if not raw or len(raw) > VIDEO_LIMIT:
            raise error("file", "Допустим непустой ролик до 40 МиБ.")
        return name, mime_type, _video_bytes(raw, mime_type, error)
    return read_attachment(upload, error=error)


def read_firmware(upload: UploadedFile, *, error: FileError) -> tuple[str, str, bytes]:
    name = _safe_filename(upload.name, error)
    if Path(name).suffix.lower() != ".bin":
        raise error("file", "Для прошивки допустим файл BIN.")
    if upload.size > FILE_LIMIT:
        raise error("file", "Максимальный размер прошивки — 10 МиБ.")
    raw = upload.read(FILE_LIMIT + 1)
    if not raw or len(raw) > FILE_LIMIT:
        raise error("file", "Допустим непустой файл до 10 МиБ.")
    return name, "application/octet-stream", raw
