from __future__ import annotations

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.common.permissions import RolePermission


class IsAdminRole(RolePermission):
    """Управление сотрудниками — только администратор (accounts.*_user)."""

    permission_codenames = ("accounts.view_user",)


class CanManageUsers(RolePermission):
    """Создание и изменение сотрудников."""

    permission_codenames = ("accounts.add_user", "accounts.change_user")


class SameOriginAuthRequest(BasePermission):
    """Защита операций, которые читают или устанавливают refresh-cookie."""

    message = "Запрос аутентификации должен быть с того же сайта"

    def has_permission(self, request: Request, view: APIView) -> bool:
        fetch_site = request.headers.get("Sec-Fetch-Site")
        if fetch_site == "same-origin":
            return True
        if fetch_site in {"cross-site", "same-site"}:
            return False
        origin = request.headers.get("Origin")
        if origin is not None:
            return origin == f"{request.scheme}://{request.get_host()}"
        return True
