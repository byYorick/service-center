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
            env={"LANG": "C.UTF-8", "OMP_THREAD_LIMIT": "1"},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise BusinessRuleViolation(
            "Не удалось распознать маркировку. Попробуйте фото меньшего размера.",
            code="ocr_failed",
            rule="D12",
            status_code=422,
        ) from exc
    text = completed.stdout[:4000].decode("utf-8", errors="replace").strip()
    marks = [line.strip() for line in text.upper().splitlines() if 2 <= len(line.strip()) <= 80]
    tokens = re.findall(r"[A-Z0-9][A-Z0-9._/-]{1,63}", text.upper())
    terms = list(dict.fromkeys([*marks, *tokens]))[:12]
    candidates = {}
    catalog = Part.objects.filter(is_active=True)
    for term in terms:
        for part in filter_identifier(catalog, term).order_by("sku")[:10]:
            candidates.setdefault(
                part.pk, {"token": term, "part": part.pk, "sku": part.sku, "name": part.name}
            )
    return {"text": text, "source": "Tesseract · eng", "candidates": list(candidates.values())[:30]}
