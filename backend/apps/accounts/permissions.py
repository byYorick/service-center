from __future__ import annotations

from apps.common.permissions import RolePermission


class IsAdminRole(RolePermission):
    """Управление сотрудниками — только администратор (accounts.*_user)."""

    permission_codenames = ("accounts.view_user",)


class CanManageUsers(RolePermission):
    """Создание и изменение сотрудников."""

    permission_codenames = ("accounts.add_user", "accounts.change_user")
