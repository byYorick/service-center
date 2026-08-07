from __future__ import annotations

from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.roles import ROLE_ADMIN, ROLE_RECEPTIONIST
from apps.common.permissions import RolePermission


class CanViewLoanerFund(RolePermission):
    """Список / карточка фонда и отчёт на руках — admin, storekeeper, receptionist."""

    message = "Недостаточно прав для просмотра подменного фонда."
    permission_codenames = ("loaners.view_loaneritem",)


class CanManageLoanerFund(RolePermission):
    """Постановка, списание единицы — admin, storekeeper."""

    message = "Недостаточно прав для управления подменным фондом."
    permission_codenames = ("loaners.add_loaneritem",)


class CanChangeLoanerItem(RolePermission):
    """Списание единицы — admin, storekeeper."""

    message = "Недостаточно прав для изменения подменной единицы."
    permission_codenames = ("loaners.change_loaneritem",)


class CanViewLoanerRepair(RolePermission):
    """Список / карточка ремонта подмены — admin, storekeeper."""

    message = "Недостаточно прав для просмотра ремонта подмены."
    permission_codenames = ("loaners.view_loanerrepair",)


class CanManageLoanerRepair(RolePermission):
    """Черновик / проведение / отмена ремонта — admin, storekeeper."""

    message = "Недостаточно прав для управления ремонтом подмены."
    permission_codenames = ("loaners.change_loanerrepair",)


class CanIssueLoaner(RolePermission):
    """Выдача и разрешение по заказу — receptionist, admin (контракт 10).

    Право change_repairorder есть и у мастера, поэтому дополнительно режем по роли.
    """

    message = "Недостаточно прав для выдачи или разрешения подмены."
    permission_codenames = ("orders.change_repairorder",)

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not super().has_permission(request, view):
            return False
        return request.user.groups.filter(name__in=(ROLE_ADMIN, ROLE_RECEPTIONIST)).exists()
