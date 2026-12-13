from __future__ import annotations

from typing import TYPE_CHECKING

from rest_framework.permissions import BasePermission

from apps.accounts.roles import ROLE_ADMIN, ROLE_RECEPTIONIST, ROLE_TECHNICIAN
from apps.accounts.services.permissions import user_role
from apps.orders.permissions import CanUpdateOrder

if TYPE_CHECKING:
    from apps.accounts.models import User


def is_diagnostics_admin(user: User) -> bool:
    return user.is_superuser or user_role(user) == ROLE_ADMIN


class CanWriteJournal(CanUpdateOrder):
    message = "Журнал диагностики ведёт мастер или администратор."

    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and (
            is_diagnostics_admin(request.user) or user_role(request.user) == ROLE_TECHNICIAN
        )


class CanRecordApproval(CanUpdateOrder):
    message = "Согласование фиксирует приёмщик или администратор."

    def has_permission(self, request, view) -> bool:
        return super().has_permission(request, view) and (
            is_diagnostics_admin(request.user) or user_role(request.user) == ROLE_RECEPTIONIST
        )


class CanAddendum(BasePermission):
    message = "Дополнение к закрытому заказу может оставить администратор."

    def has_permission(self, request, view) -> bool:
        return request.user.is_authenticated and is_diagnostics_admin(request.user)


class CanPublishDiagnosticTemplate(BasePermission):
    message = "Версии шаблонов диагностики публикует администратор."

    def has_permission(self, request, view) -> bool:
        return request.user.is_authenticated and is_diagnostics_admin(request.user)
