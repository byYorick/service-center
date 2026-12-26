from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class OrderStatus(models.TextChoices):
    ACCEPTED = "accepted", "Принят"
    DIAGNOSTICS = "diagnostics", "Диагностика"
    APPROVAL = "approval", "Согласование"
    AWAITING_PARTS = "awaiting_parts", "Ожидание запчастей"
    IN_REPAIR = "in_repair", "В ремонте"
    QUALITY_CHECK = "quality_check", "Контроль качества"
    READY = "ready", "Готов к выдаче"
    ISSUED = "issued", "Выдан"
    DECLINED = "declined", "Отказ клиента"
    IRREPARABLE = "irreparable", "Неремонтопригоден"


class ClosureType(models.TextChoices):
    REPAIR = "repair", "Ремонт"
    EXCHANGE = "exchange", "Обмен"
    DECLINED = "declined", "Отказ"
    IRREPARABLE = "irreparable", "Неремонтопригоден"


class OrderUrgency(models.TextChoices):
    NORMAL = "normal", "Обычная"
    URGENT = "urgent", "Срочная"


class WorkType(TimeStampedModel):
    name = models.CharField("Наименование", max_length=255)
    price = models.DecimalField(
        "Цена",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    default_duration = models.PositiveIntegerField(
        "Длительность по умолчанию, мин",
        default=0,
    )
    category = models.CharField("Категория", max_length=128, blank=True, default="")
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Вид работ"
        verbose_name_plural = "Виды работ"
        ordering = ("category", "name")

    def __str__(self) -> str:
        return self.name


class OrderNumberCounter(models.Model):
    """Счётчик номеров заказ-нарядов по годам (BR-13). Не max+1 по таблице заказов."""

    year = models.PositiveIntegerField("Год", unique=True)
    last_value = models.PositiveIntegerField("Последний номер", default=0)

    class Meta:
        verbose_name = "Счётчик номеров заказов"
        verbose_name_plural = "Счётчики номеров заказов"

    def __str__(self) -> str:
        return f"{self.year}: {self.last_value}"


class RepairOrder(TimeStampedModel):
    number = models.CharField("Номер", max_length=16, unique=True)
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="orders",
        verbose_name="Клиент",
    )
    device = models.ForeignKey(
        "clients.Device",
        on_delete=models.PROTECT,
        related_name="orders",
        verbose_name="Оборудование",
    )
    equipment_model = models.ForeignKey(
        "equipment.EquipmentModel",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    equipment_revision = models.ForeignKey(
        "equipment.EquipmentRevision",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    board_revision = models.ForeignKey(
        "equipment.BoardRevision",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    fault_code = models.ForeignKey(
        "equipment.FaultCode",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
    )
    device_location = models.ForeignKey(
        "warehouse.StorageLocation",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="equipment_orders",
    )
    status = models.CharField(
        "Статус",
        max_length=32,
        choices=OrderStatus.choices,
        default=OrderStatus.ACCEPTED,
        db_index=True,
    )
    closure_type = models.CharField(
        "Тип закрытия",
        max_length=32,
        choices=ClosureType.choices,
        blank=True,
        default="",
    )
    receptionist = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders_received",
        verbose_name="Приёмщик",
    )
    technician = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders_assigned",
        verbose_name="Мастер",
        null=True,
        blank=True,
    )
    accepted_at = models.DateTimeField("Принят")
    callback_on = models.DateField(null=True, blank=True, db_index=True)
    next_action = models.CharField(max_length=180, blank=True)
    promised_at = models.DateTimeField("Срок", null=True, blank=True)
    closed_at = models.DateTimeField("Закрыт", null=True, blank=True)
    defect_declared = models.TextField("Неисправность со слов клиента")
    completeness = models.TextField("Комплектность", blank=True, default="")
    appearance = models.TextField("Внешнее состояние", blank=True, default="")
    diagnosis = models.TextField("Заключение мастера", blank=True, default="")
    urgency = models.CharField(
        "Срочность",
        max_length=16,
        choices=OrderUrgency.choices,
        default=OrderUrgency.NORMAL,
    )
    estimate = models.DecimalField(
        "Предварительная стоимость",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    discount = models.DecimalField(
        "Скидка",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    warranty_days = models.PositiveIntegerField("Гарантия, дней", default=30)
    # BR-20: гарантийный цикл — новый заказ с ссылкой на исходный; исходный не меняется.
    warranty_of = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="warranty_children",
        verbose_name="Гарантия по заказу",
        null=True,
        blank=True,
    )
    barcode = models.CharField("Штрихкод", max_length=32, unique=True, blank=True, default="")
    # Отметка выдачи с долгом по решению администратора (BR-17).
    # В плане 08 — closed_with_debt; в коде/контракте 06 закреплено issued_with_debt.
    issued_with_debt = models.BooleanField("Выдан с долгом", default=False)

    class Meta:
        verbose_name = "Заказ-наряд"
        verbose_name_plural = "Заказ-наряды"
        ordering = ("-accepted_at", "-id")
        permissions = [
            ("close_order_with_debt", "Может выдать заказ с долгом"),
        ]
        indexes = [
            models.Index(fields=["-accepted_at", "-id"], name="orders_accepted_id_idx"),
            models.Index(fields=["status", "promised_at"], name="orders_status_promised_idx"),
            models.Index(fields=["technician", "status"], name="orders_tech_status_idx"),
        ]

    def __str__(self) -> str:
        return self.number


class StatusChange(models.Model):
    """История статусов неизменяема (BR-15): только append, без updated_at."""

    order = models.ForeignKey(
        RepairOrder,
        on_delete=models.PROTECT,
        related_name="status_changes",
        verbose_name="Заказ",
    )
    from_status = models.CharField(
        "Из статуса",
        max_length=32,
        blank=True,
        default="",
    )
    to_status = models.CharField(
        "В статус",
        max_length=32,
        choices=OrderStatus.choices,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="order_status_changes",
        verbose_name="Автор",
    )
    created_at = models.DateTimeField("Когда", auto_now_add=True)
    comment = models.TextField("Комментарий", blank=True, default="")

    class Meta:
        verbose_name = "Смена статуса"
        verbose_name_plural = "Смены статусов"
        ordering = ("created_at", "id")

    def __str__(self) -> str:
        return f"{self.order_id}: {self.from_status} → {self.to_status}"


class OrderWork(TimeStampedModel):
    order = models.ForeignKey(
        RepairOrder,
        on_delete=models.PROTECT,
        related_name="works",
        verbose_name="Заказ",
    )
    work_type = models.ForeignKey(
        WorkType,
        on_delete=models.PROTECT,
        related_name="order_works",
        verbose_name="Вид работ",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
        default=Decimal("1"),
    )
    price = models.DecimalField("Цена", max_digits=12, decimal_places=2)
    duration_minutes = models.PositiveSmallIntegerField(
        "Затраченное время, мин", null=True, blank=True
    )
    performer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="performed_works",
        verbose_name="Исполнитель",
        null=True,
        blank=True,
    )
    discount = models.DecimalField(
        "Скидка по строке",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )

    class Meta:
        verbose_name = "Работа в заказе"
        verbose_name_plural = "Работы в заказе"
        ordering = ("id",)

    def __str__(self) -> str:
        return f"{self.order_id}: {self.work_type_id}"


class RepairPartRequirement(TimeStampedModel):
    order = models.ForeignKey(
        RepairOrder, on_delete=models.PROTECT, related_name="part_requirements"
    )
    part = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, related_name="repair_requirements"
    )
    quantity = models.DecimalField("Требуется", max_digits=12, decimal_places=3)
    comment = models.CharField("Комментарий", max_length=1000, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cancelled_part_requirements",
        null=True,
        blank=True,
    )

    class Meta:
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0), name="repair_requirement_positive"
            ),
        ]


class OrderPart(TimeStampedModel):
    order = models.ForeignKey(
        RepairOrder,
        on_delete=models.PROTECT,
        related_name="parts",
        verbose_name="Заказ",
    )
    lot = models.ForeignKey(
        "warehouse.StockLot",
        on_delete=models.PROTECT,
        related_name="order_parts",
        verbose_name="Партия",
    )
    reservation = models.ForeignKey(
        "warehouse.StockReservation",
        on_delete=models.PROTECT,
        related_name="order_parts",
        null=True,
        blank=True,
    )
    alternative = models.ForeignKey(
        "warehouse.PartAlternative",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="order_parts",
    )
    quantity = models.DecimalField("Количество", max_digits=12, decimal_places=3)
    price = models.DecimalField("Цена", max_digits=12, decimal_places=2)
    unit_cost = models.DecimalField("Себестоимость", max_digits=12, decimal_places=2)
    is_consignment = models.BooleanField("Давальческая", default=False)
    # Склад списания — для возврата при remove_part (в domain-model нет, техническое поле).
    warehouse = models.ForeignKey(
        "clients.Warehouse",
        on_delete=models.PROTECT,
        related_name="order_parts",
        verbose_name="Склад списания",
    )

    class Meta:
        verbose_name = "Запчасть в заказе"
        verbose_name_plural = "Запчасти в заказе"
        ordering = ("id",)

    def __str__(self) -> str:
        return f"{self.order_id}: lot {self.lot_id} × {self.quantity}"


class RemovedComponent(TimeStampedModel):
    class Fate(models.TextChoices):
        RETURN = "return", "Вернуть клиенту"
        CHECK = "check", "Оставить на проверку"
        TRANSFER = "transfer", "Передать сервису по документу"

    order = models.ForeignKey(
        RepairOrder, on_delete=models.PROTECT, related_name="removed_components"
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    name = models.CharField(max_length=180)
    quantity = models.PositiveIntegerField()
    fate = models.CharField(max_length=16, choices=Fate.choices)
    basis = models.CharField(max_length=180, blank=True)
