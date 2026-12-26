from __future__ import annotations

from django.db import transaction

from apps.common.phone import normalize_phone
from apps.trade.models import Supplier


@transaction.atomic
def create_supplier(
    *,
    name: str,
    phone: str = "",
    contact_person: str = "",
    website: str = "",
    note: str = "",
    is_active: bool = True,
) -> Supplier:
    return Supplier.objects.create(
        name=name.strip(),
        phone=normalize_phone(phone),
        contact_person=contact_person.strip(),
        website=website.strip(),
        note=note,
        is_active=is_active,
    )


@transaction.atomic
def update_supplier(
    *,
    supplier: Supplier,
    name: str | None = None,
    phone: str | None = None,
    contact_person: str | None = None,
    website: str | None = None,
    note: str | None = None,
    is_active: bool | None = None,
) -> Supplier:
    if name is not None:
        supplier.name = name.strip()
    if phone is not None:
        supplier.phone = normalize_phone(phone)
    if contact_person is not None:
        supplier.contact_person = contact_person.strip()
    if website is not None:
        supplier.website = website.strip()
    if note is not None:
        supplier.note = note
    if is_active is not None:
        supplier.is_active = is_active
    supplier.save()
    return supplier


@transaction.atomic
def deactivate_supplier(*, supplier: Supplier) -> Supplier:
    supplier.is_active = False
    supplier.save(update_fields=["is_active", "updated_at"])
    return supplier
