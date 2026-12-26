from __future__ import annotations

from typing import ClassVar

from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView


class RolePermission(BasePermission):
    """
    Базовый пермишен по кодам Django-разрешений (AR-16).

    Подклассы задают `permission_codenames` — строки вида `app_label.codename`.
    Пустой кортеж означает любого аутентифицированного пользователя.
    """

    permission_codenames: ClassVar[tuple[str, ...]] = ()
    message = "Недостаточно прав для выполнения действия."

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        if not self.permission_codenames:
            return True
        return user.has_perms(self.permission_codenames)


class IsAuthenticatedReadOnlyOr(RolePermission):
    """Чтение для авторизованных пользователей, запись по разрешениям подкласса."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        return super().has_permission(request, view)


class CanViewOrEditCompanySettings(IsAuthenticatedReadOnlyOr):
    """Чтение — любой аутентифицированный; изменение — admin (change_companysettings)."""

    permission_codenames = ("common.change_companysettings",)


class CanDeactivateCatalogEntry(RolePermission):
    """Допуск к действию. Физическое удаление проверяется отдельно."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        return any(user.has_perm(code) for code in self.permission_codenames)
