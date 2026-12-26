"""Чтение сотрудников для других приложений (назначение мастера и т.п.)."""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models import QuerySet

from apps.accounts.roles import REPAIR_ASSIGNEE_ROLES

User = get_user_model()


def list_active_technicians() -> QuerySet:
    """Активные мастера и администраторы для выбора в заказ-наряде (назначение / фильтр)."""
    return (
        User.objects.filter(is_active=True, groups__name__in=REPAIR_ASSIGNEE_ROLES)
        .distinct()
        .order_by("full_name", "username")
    )
