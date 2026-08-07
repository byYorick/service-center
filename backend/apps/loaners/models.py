from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel
from apps.warehouse.models import LotCondition


class LoanerItemState(models.TextChoices):
    IN_FUND = "in_fund", "В фонде"
    AT_CLIENT = "at_client", "У клиента"
    SOLD = "sold", "Продана / обменена"
    REPAIRING = "repairing", "На восстановлении"
    WRITTEN_OFF = "written_off", "Списана"


class LoanerOrigin(models.TextChoices):
    PURCHASE = "purchase", "Закупка"
    EXCHANGE = "exchange", "Обменный фонд"
    OWN_STOCK = "own_stock", "Собственные остатки"


class LoanerResolution(models.TextChoices):
    PENDING = "pending", "Открыта"
    RETURNED = "returned", "Возврат"
    EXCHANGED = "exchanged", "Обмен"
    LOST = "lost", "Утрата"


class DepositAction(models.TextChoices):
    """Действие с залогом при возврате подмены (BR-24)."""

    REFUND = "refund", "Вернуть клиенту"
    APPLY = "apply", "Зачесть в оплату заказа"


class LoanerItem(TimeStampedModel):
    part = models.ForeignKey(
        "warehouse.Part",
        on_delete=models.PROTECT,
        related_name="loaner_items",
        verbose_name="Номенклатура",
    )
    inventory_no = models.CharField("Инвентарный номер", max_length=64, unique=True)
    serial_number = models.CharField("Серийный номер", max_length=128, blank=True, default="")
    condition = models.CharField(
        "Состояние",
        max_length=32,
        choices=LotCondition.choices,
        default=LotCondition.USED,
    )
    state = models.CharField(
        "Состояние в фонде",
        max_length=32,
        choices=LoanerItemState.choices,
        default=LoanerItemState.IN_FUND,
        db_index=True,
    )
    exchange_price = models.DecimalField(
        "Цена при обмене",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    acquired_cost = models.DecimalField(
        "Стоимость поступления",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    invested_cost = models.DecimalField(
        "Вложения в восстановление",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    origin = models.CharField(
        "Источник поступления",
        max_length=32,
        choices=LoanerOrigin.choices,
    )
    origin_order = models.ForeignKey(
        "orders.RepairOrder",
        on_delete=models.PROTECT,
        related_name="originated_loaner_items",
        verbose_name="Заказ-источник",
        null=True,
        blank=True,
    )
    barcode = models.CharField("Штрихкод", max_length=32, unique=True, blank=True, default="")

    class Meta:
        verbose_name = "Подменная единица"
        verbose_name_plural = "Подменные единицы"
        ordering = ("inventory_no",)
        constraints = [
            models.CheckConstraint(
                condition=Q(exchange_price__gte=0),
                name="loaners_item_exchange_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(acquired_cost__gte=0),
                name="loaners_item_acquired_cost_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(invested_cost__gte=0),
                name="loaners_item_invested_cost_non_negative",
            ),
        ]
        indexes = [
            models.Index(fields=["state", "part"], name="loaners_item_state_part_idx"),
            models.Index(fields=["barcode"], name="loaners_item_barcode_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.inventory_no} ({self.get_state_display()})"


class LoanerIssue(TimeStampedModel):
    order = models.ForeignKey(
        "orders.RepairOrder",
        on_delete=models.PROTECT,
        related_name="loaner_issues",
        verbose_name="Заказ",
    )
    item = models.ForeignKey(
        LoanerItem,
        on_delete=models.PROTECT,
        related_name="issues",
        verbose_name="Подменная единица",
    )
    issued_at = models.DateTimeField("Выдана")
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="loaner_issues_issued",
        verbose_name="Выдал",
    )
    due_date = models.DateField("Срок возврата")
    deposit_amount = models.DecimalField(
        "Залог",
        max_digits=12,
        decimal_places=2,
    )
    resolution = models.CharField(
        "Исход",
        max_length=32,
        choices=LoanerResolution.choices,
        default=LoanerResolution.PENDING,
        db_index=True,
    )
    resolved_at = models.DateTimeField("Разрешена", null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="loaner_issues_resolved",
        verbose_name="Разрешил",
        null=True,
        blank=True,
    )
    condition_on_return = models.CharField(
        "Состояние при возврате",
        max_length=32,
        choices=LotCondition.choices,
        blank=True,
        default="",
    )
    comment = models.TextField("Комментарий", blank=True, default="")

    class Meta:
        verbose_name = "Выдача подмены"
        verbose_name_plural = "Выдачи подмен"
        ordering = ("-issued_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(deposit_amount__gte=0),
                name="loaners_issue_deposit_non_negative",
            ),
            # У единицы не более одной выдачи с исходом pending.
            models.UniqueConstraint(
                fields=("item",),
                condition=Q(resolution="pending"),
                name="loaners_issue_one_pending_per_item",
            ),
        ]
        indexes = [
            models.Index(fields=["order", "resolution"], name="loaners_issue_order_res_idx"),
            models.Index(fields=["due_date", "resolution"], name="loaners_issue_due_res_idx"),
        ]

    def __str__(self) -> str:
        return f"Выдача {self.pk}: {self.item_id} → заказ {self.order_id}"


class LoanerRepairStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведён"
    VOIDED = "voided", "Отменён"


class LoanerRepair(TimeStampedModel):
    """Учётный документ восстановления подменной единицы (BR-27, BR-46)."""

    item = models.ForeignKey(
        LoanerItem,
        on_delete=models.PROTECT,
        related_name="repairs",
        verbose_name="Единица фонда",
    )
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=LoanerRepairStatus.choices,
        default=LoanerRepairStatus.DRAFT,
        db_index=True,
    )
    note = models.TextField("Примечание", blank=True, default="")
    posted_at = models.DateTimeField("Проведён", null=True, blank=True)
    voided_at = models.DateTimeField("Отменён", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="loaner_repairs_created",
        verbose_name="Автор",
    )

    class Meta:
        verbose_name = "Ремонт подмены"
        verbose_name_plural = "Ремонты подмен"
        ordering = ("-created_at", "-id")
        constraints = [
            # Не больше одного черновика на единицу одновременно (BR-46).
            models.UniqueConstraint(
                fields=("item",),
                condition=Q(status="draft"),
                name="loaners_repair_one_draft_per_item",
            ),
        ]
        indexes = [
            models.Index(fields=["status", "created_at"], name="loaners_repair_st_cr_idx"),
            models.Index(fields=["item", "status"], name="loaners_repair_item_st_idx"),
        ]

    def __str__(self) -> str:
        return f"Ремонт подмены #{self.pk} ({self.get_status_display()})"


class LoanerRepairPart(TimeStampedModel):
    repair = models.ForeignKey(
        LoanerRepair,
        on_delete=models.CASCADE,
        related_name="parts",
        verbose_name="Ремонт",
    )
    lot = models.ForeignKey(
        "warehouse.StockLot",
        on_delete=models.PROTECT,
        related_name="loaner_repair_parts",
        verbose_name="Партия",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
    )
    # Снимок себестоимости при проведении (BR-27); до post — null.
    unit_cost = models.DecimalField(
        "Себестоимость единицы",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Позиция ремонта подмены"
        verbose_name_plural = "Позиции ремонта подмены"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="loaners_repairpart_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__isnull=True) | Q(unit_cost__gte=0),
                name="loaners_repairpart_unit_cost_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Ремонт {self.repair_id}: партия {self.lot_id} × {self.quantity}"


class LoanerRepairWork(TimeStampedModel):
    repair = models.ForeignKey(
        LoanerRepair,
        on_delete=models.CASCADE,
        related_name="works",
        verbose_name="Ремонт",
    )
    work_type = models.ForeignKey(
        "orders.WorkType",
        on_delete=models.PROTECT,
        related_name="loaner_repair_works",
        verbose_name="Вид работ",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
        default=Decimal("1"),
    )
    price = models.DecimalField(
        "Стоимость вложения",
        max_digits=12,
        decimal_places=2,
    )

    class Meta:
        verbose_name = "Работа ремонта подмены"
        verbose_name_plural = "Работы ремонта подмены"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="loaners_repairwork_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="loaners_repairwork_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Ремонт {self.repair_id}: {self.work_type_id} × {self.quantity}"
