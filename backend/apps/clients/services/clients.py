from __future__ import annotations

from django.db import transaction

from apps.clients.models import Client, ClientKind
from apps.common.exceptions import BusinessRuleViolation
from apps.common.phone import normalize_phone


def _validate_organization_inn(*, kind: str, inn: str) -> None:
    if kind == ClientKind.ORGANIZATION and not (inn or "").strip():
        raise BusinessRuleViolation(
            "Для организации обязателен ИНН",
            code="organization_inn_required",
            rule="",
            fields={"inn": ["Укажите ИНН организации"]},
        )


@transaction.atomic
def create_client(
    *,
    kind: str,
    name: str,
    phone: str = "",
    social: str = "",
    email: str = "",
    inn: str = "",
    legal_address: str = "",
    note: str = "",
    skip_approval: bool = False,
    is_active: bool = True,
) -> Client:
    _validate_organization_inn(kind=kind, inn=inn)
    return Client.objects.create(
        kind=kind,
        name=name.strip(),
        phone=normalize_phone(phone),
        social=social.strip(),
        email=email.strip(),
        inn=inn.strip(),
        legal_address=legal_address.strip(),
        note=note,
        skip_approval=skip_approval,
        is_active=is_active,
    )


@transaction.atomic
def update_client(
    *,
    client: Client,
    kind: str | None = None,
    name: str | None = None,
    phone: str | None = None,
    social: str | None = None,
    email: str | None = None,
    inn: str | None = None,
    legal_address: str | None = None,
    note: str | None = None,
    skip_approval: bool | None = None,
    is_active: bool | None = None,
) -> Client:
    next_kind = kind if kind is not None else client.kind
    next_inn = inn if inn is not None else client.inn
    _validate_organization_inn(kind=next_kind, inn=next_inn)

    if kind is not None:
        client.kind = kind
    if name is not None:
        client.name = name.strip()
    if phone is not None:
        client.phone = normalize_phone(phone)
    if social is not None:
        client.social = social.strip()
    if email is not None:
        client.email = email.strip()
    if inn is not None:
        client.inn = inn.strip()
    if legal_address is not None:
        client.legal_address = legal_address.strip()
    if note is not None:
        client.note = note
    if skip_approval is not None:
        client.skip_approval = skip_approval
    if is_active is not None:
        client.is_active = is_active
    client.save()
    return client


@transaction.atomic
def deactivate_client(*, client: Client) -> Client:
    client.is_active = False
    client.save(update_fields=["is_active", "updated_at"])
    return client
