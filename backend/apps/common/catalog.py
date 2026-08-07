"""Общие хелперы API справочников: фильтр активности и удаление."""

from __future__ import annotations

from django.db.models import ProtectedError, QuerySet
from rest_framework.request import Request

from apps.accounts.roles import ROLE_ADMIN
from apps.accounts.services.permissions import user_role
from apps.common.exceptions import BusinessRuleViolation


def parse_bool_query(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in {"1", "true", "yes", "on"}


def ensure_can_include_inactive(request: Request) -> None:
    """Параметр include_inactive=true — только администратор (контракт слоя 03)."""
    if user_role(request.user) == ROLE_ADMIN or request.user.is_superuser:
        return
    raise BusinessRuleViolation(
        "Просмотр неактивных записей доступен только администратору",
        code="permission_denied",
        rule="",
        status_code=403,
    )


def apply_catalog_active_filter(
    queryset: QuerySet,
    request: Request,
    *,
    active_field: str = "is_active",
) -> QuerySet:
    """
    По умолчанию скрывает неактивные.
    `include_inactive=true` — все записи (только admin).
    Явный `is_active` обрабатывается django-filter и не дублируется здесь,
    если параметр уже передан.
    """
    include_inactive = parse_bool_query(request.query_params.get("include_inactive"))
    if include_inactive:
        ensure_can_include_inactive(request)
        return queryset

    if active_field in request.query_params:
        return queryset
    return queryset.filter(**{active_field: True})


def hard_or_soft_delete(
    *,
    instance,
    request: Request,
    deactivate,
) -> None:
    """
    DELETE: деактивация для обычных ролей; жёсткое удаление — admin
    (при отсутствии защищённых ссылок).
    """
    if user_role(request.user) == ROLE_ADMIN or request.user.is_superuser:
        try:
            instance.delete()
        except ProtectedError as exc:
            raise BusinessRuleViolation(
                "Нельзя удалить: есть связанные объекты",
                code="protected_delete",
                rule="",
                fields={},
            ) from exc
        return
    deactivate(instance)
