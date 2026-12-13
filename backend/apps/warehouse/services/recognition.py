import re
import subprocess
from pathlib import Path

from django.conf import settings

from apps.common.exceptions import BusinessRuleViolation
from apps.common.private_files import read_attachment
from apps.warehouse.component_selectors import filter_identifier
from apps.warehouse.models import Part


def _invalid(field, message):
    return BusinessRuleViolation(
        message, code="invalid_marking_image", rule="D07", fields={field: [message]}
    )


def recognize(upload):
    command = Path(settings.OCR_TESSERACT_BIN)
    if not command.is_absolute() or not command.is_file():
        raise BusinessRuleViolation(
            "Локальное распознавание не настроено. Поиск по маркировке доступен вручную.",
            code="ocr_unavailable",
            rule="D12",
            status_code=503,
        )
    _, mime_type, raw = read_attachment(upload, error=_invalid)
    if not mime_type.startswith("image/"):
        raise _invalid("file", "Для распознавания допустимы только JPEG и PNG.")
    try:
        completed = subprocess.run(
            [str(command), "stdin", "stdout", "-l", "eng", "--psm", "6"],
            input=raw,
            capture_output=True,
            check=True,
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BusinessRuleViolation(
            "Не удалось распознать маркировку. Попробуйте фото меньшего размера.",
            code="ocr_failed",
            rule="D12",
            status_code=422,
        ) from exc
    text = completed.stdout[:4000].decode("utf-8", errors="replace").strip()
    tokens = list(dict.fromkeys(re.findall(r"[A-Za-z0-9][A-Za-z0-9._/-]{2,63}", text.upper())))[:12]
    results = []
    for token in tokens:
        matches = filter_identifier(Part.objects.filter(is_active=True), token).order_by("sku")[:10]
        results.extend(
            {"token": token, "part": part.pk, "sku": part.sku, "name": part.name}
            for part in matches
        )
    return {"text": text, "source": "Tesseract · eng", "candidates": results[:30]}
