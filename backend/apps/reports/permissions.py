"""Права доступа к отчётам (AR-16, BR-39)."""

from __future__ import annotations

from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.common.permissions import RolePermission
from apps.warehouse.permissions import user_can_view_cost


class CanViewReports(RolePermission):
    """Любой аутентифицированный пользователь может открыть отчёт / dashboard."""

    message = "Недостаточно прав для просмотра отчётов."
    permission_codenames = ()


class CanViewCostReport(BasePermission):
    """Отчёты с себестоимостью / маржой — warehouse.view_cost (BR-39)."""

    message = "Недостаточно прав для просмотра себестоимости и маржи."

    def has_permission(self, request: Request, view: APIView) -> bool:
        return user_can_view_cost(request.user)
