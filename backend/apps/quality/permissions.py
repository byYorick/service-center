from __future__ import annotations

from rest_framework.permissions import BasePermission

from apps.diagnostics.permissions import is_diagnostics_admin
from apps.orders.permissions import CanViewOrder


class CanManageQuality(CanViewOrder):
    message = "Операция доступна только администратору."

    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and is_diagnostics_admin(request.user)


class CanReadOrManageTemplates(BasePermission):
    def has_permission(self, request, view) -> bool:
        permission = CanManageQuality() if request.method == "POST" else CanViewOrder()
        return permission.has_permission(request, view)
