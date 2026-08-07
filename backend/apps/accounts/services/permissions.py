from __future__ import annotations

from apps.accounts.models import User
from apps.accounts.roles import ROLE_PRIORITY


def user_role(user: User) -> str | None:
    """Основная роль сотрудника по членству в группе."""
    if not user.is_authenticated:
        return None
    group_names = set(user.groups.values_list("name", flat=True))
    for role in ROLE_PRIORITY:
        if role in group_names:
            return role
    return None


def list_permission_codes(user: User) -> list[str]:
    """Плоский список кодов разрешений (`app_label.codename`) для фронтенда."""
    if not user.is_authenticated:
        return []
    if user.is_superuser:
        from django.contrib.auth.models import Permission

        codes = Permission.objects.select_related("content_type").values_list(
            "content_type__app_label",
            "codename",
        )
        return sorted(f"{app}.{codename}" for app, codename in codes)
    return sorted(user.get_all_permissions())
