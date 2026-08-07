"""Создаёт единственную запись CompanySettings из переменных окружения."""

from __future__ import annotations

import re

from django.conf import settings
from django.db import migrations

_DIGITS_RE = re.compile(r"\D+")


def _normalize_phone(value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return ""
    digits = _DIGITS_RE.sub("", raw)
    if not digits:
        return ""
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    if len(digits) == 11 and digits.startswith("7"):
        return f"+{digits}"
    if raw.startswith("+"):
        return f"+{digits}"
    return digits


def create_company_settings(apps, schema_editor) -> None:
    CompanySettings = apps.get_model("common", "CompanySettings")
    # Не перезаписываем то, что мог изменить владелец сервиса (AR-22).
    if CompanySettings.objects.exists():
        return
    CompanySettings.objects.create(
        name=getattr(settings, "COMPANY_NAME", "Сервисный центр") or "Сервисный центр",
        phone=_normalize_phone(getattr(settings, "COMPANY_PHONE", "") or ""),
        address=getattr(settings, "COMPANY_ADDRESS", "") or "",
        storage_terms="",
        default_warranty_days=30,
        loaner_obligations_text="",
    )


def noop_reverse(apps, schema_editor) -> None:
    # Не удаляем: владелец мог отредактировать реквизиты (AR-22).
    pass


class Migration(migrations.Migration):
    dependencies = [
        ("common", "0001_catalogs_initial"),
    ]

    operations = [
        migrations.RunPython(create_company_settings, noop_reverse),
    ]
