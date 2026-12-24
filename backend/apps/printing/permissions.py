from __future__ import annotations

from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.roles import ROLE_ADMIN
from apps.common.permissions import RolePermission
from apps.printing.models import LabelTemplate, PrintJob

# Просмотр объекта этикетки / скана — по типу шаблона.
TEMPLATE_VIEW_PERMS: dict[str, str] = {
    LabelTemplate.ORDER: "orders.view_repairorder",
    LabelTemplate.LOT: "warehouse.view_stocklot",
    LabelTemplate.LOANER_ITEM: "loaners.view_loaneritem",
    LabelTemplate.WAREHOUSE: "clients.view_warehouse",
    LabelTemplate.LOCATION: "warehouse.view_stocklot",
}


class CanPrintLabels(RolePermission):
    """Печать / preview / batch — аутентифицированный с правом создания задания."""

    message = "Недостаточно прав для печати этикеток."
    permission_codenames = ("printing.add_printjob",)


class CanViewPrintJobs(RolePermission):
    """Журнал заданий печати."""

    message = "Недостаточно прав для просмотра журнала печати."
    permission_codenames = ("printing.view_printjob",)


class CanRetryPrintJob(RolePermission):
    """Повтор задания — владелец или admin."""

    message = "Недостаточно прав для повтора задания печати."
    permission_codenames = ("printing.view_printjob",)

    def has_object_permission(self, request: Request, view: APIView, obj: PrintJob) -> bool:
        user = request.user
        if user is None or not user.is_authenticated:
            return False
        if user.groups.filter(name=ROLE_ADMIN).exists():
            return True
        return obj.user_id == user.pk


class CanManagePrinter(RolePermission):
    """Настройки и команды принтера доступны только администратору."""

    message = "Недостаточно прав для управления принтером этикеток."
    permission_codenames = ("accounts.view_user",)

    def has_permission(self, request: Request, view: APIView) -> bool:
        return (
            super().has_permission(request, view)
            and request.user.groups.filter(name=ROLE_ADMIN).exists()
        )


class CanScanBarcode(RolePermission):
    """Разбор штрихкода — любой аутентифицированный."""

    message = "Недостаточно прав для сканирования."
    permission_codenames = ()
