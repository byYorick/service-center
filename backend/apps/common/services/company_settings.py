from __future__ import annotations

from django.conf import settings
from django.db import transaction

from apps.common.models import CompanySettings
from apps.common.phone import normalize_phone


def get_company_settings() -> CompanySettings:
    """Возвращает единственную запись настроек (создаёт при отсутствии)."""
    settings_row = CompanySettings.objects.order_by("pk").first()
    if settings_row is not None:
        return settings_row
    return CompanySettings.objects.create(
        name=settings.COMPANY_NAME,
        phone=normalize_phone(settings.COMPANY_PHONE),
        address=settings.COMPANY_ADDRESS,
    )


@transaction.atomic
def update_company_settings(
    *,
    name: str | None = None,
    phone: str | None = None,
    address: str | None = None,
    storage_terms: str | None = None,
    default_warranty_days: int | None = None,
    loaner_obligations_text: str | None = None,
) -> CompanySettings:
    row = CompanySettings.objects.select_for_update().get(pk=get_company_settings().pk)
    if name is not None:
        row.name = name.strip()
    if phone is not None:
        row.phone = normalize_phone(phone)
    if address is not None:
        row.address = address.strip()
    if storage_terms is not None:
        row.storage_terms = storage_terms
    if default_warranty_days is not None:
        row.default_warranty_days = default_warranty_days
    if loaner_obligations_text is not None:
        row.loaner_obligations_text = loaner_obligations_text
    row.save()
    return row
