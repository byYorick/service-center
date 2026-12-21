from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.common.models import TimeStampedModel


class CashDirection(models.TextChoices):
    IN = "in", "Приход"
    OUT = "out", "Расход"


class CashKind(models.TextChoices):
    REPAIR_REVENUE = "repair_revenue", "Выручка по ремонту"
    SALE_REVENUE = "sale_revenue", "Выручка по продаже"
    DEPOSIT_IN = "deposit_in", "Приём залога"
    DEPOSIT_OUT = "deposit_out", "Возврат залога"
    DEPOSIT_APPLIED = "deposit_applied", "Зачёт залога"
    PURCHASE_EXPENSE = "purchase_expense", "Расход на закупку"
    OTHER_IN = "other_in", "Прочий приход"
    OTHER_OUT = "other_out", "Прочий расход"


class PaymentMethod(models.TextChoices):
    CASH = "cash", "Наличные"
    CARD = "card", "Карта"
    TRANSFER = "transfer", "Перевод"


class PaymentKind(models.TextChoices):
    ADVANCE = "advance", "Аванс"
    FINAL = "final", "Доплата"
    DEPOSIT_APPLIED = "deposit_applied", "Зачёт залога"
    REFUND = "refund", "Возврат"


class CashTransaction(models.Model):
    """Кассовая операция. Проведённые записи неизменяемы (BR-33)."""

    direction = models.CharField(
        "Направление",
        max_length=8,
        choices=CashDirection.choices,
    )
    kind = models.CharField(
        "Вид",
        max_length=32,
        choices=CashKind.choices,
        db_index=True,
    )
    amount = models.DecimalField(
        "Сумма",
        max_digits=12,
        decimal_places=2,
    )
    method = models.CharField(
        "Способ",
        max_length=16,
        choices=PaymentMethod.choices,
    )
    document_ref = models.CharField("Документ-основание", max_length=128)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="cash_transactions",
        verbose_name="Автор",
    )
    created_at = models.DateTimeField("Создано", auto_now_add=True, db_index=True)
    comment = models.TextField("Комментарий", blank=True, default="")
    reverses = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="reversed_by",
        verbose_name="Отменяет операцию",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Кассовая операция"
        verbose_name_plural = "Кассовые операции"
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="finance_cashtransaction_amount_positive",
            ),
            # BR-33. Один исходный документ кассы допускает только одно сторно.
            models.UniqueConstraint(
                fields=["reverses"],
                condition=Q(reverses__isnull=False),
                name="finance_unique_cash_reversal",
            ),
        ]
        indexes = [
            models.Index(fields=["kind", "created_at"], name="finance_cash_kind_created_idx"),
            models.Index(fields=["method", "created_at"], name="finance_cash_method_cr_idx"),
            models.Index(fields=["document_ref"], name="finance_cash_doc_ref_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.get_kind_display()} {self.amount} ({self.direction})"


class Payment(TimeStampedModel):
    """Оплата по заказу или продаже. Всегда ровно одна кассовая проводка (BR-30)."""

    order = models.ForeignKey(
        "orders.RepairOrder",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="Заказ",
        null=True,
        blank=True,
    )
    sale = models.ForeignKey(
        "trade.Sale",
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="Продажа",
        null=True,
        blank=True,
    )
    amount = models.DecimalField(
        "Сумма",
        max_digits=12,
        decimal_places=2,
    )
    method = models.CharField(
        "Способ",
        max_length=16,
        choices=PaymentMethod.choices,
    )
    kind = models.CharField(
        "Вид",
        max_length=32,
        choices=PaymentKind.choices,
    )
    cash_transaction = models.OneToOneField(
        CashTransaction,
        on_delete=models.PROTECT,
        related_name="payment",
        verbose_name="Кассовая операция",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payments",
        verbose_name="Принял",
    )

    class Meta:
        verbose_name = "Оплата"
        verbose_name_plural = "Оплаты"
        ordering = ("-created_at", "-id")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount__gt=0),
                name="finance_payment_amount_positive",
            ),
            # Ровно одно из order|sale (слой 09).
            models.CheckConstraint(
                condition=(
                    Q(order__isnull=False, sale__isnull=True)
                    | Q(order__isnull=True, sale__isnull=False)
                ),
                name="finance_payment_order_xor_sale",
            ),
        ]
        indexes = [
            models.Index(fields=["order", "kind"], name="finance_payment_order_kind_idx"),
            models.Index(fields=["sale", "kind"], name="finance_payment_sale_kind_idx"),
        ]

    def __str__(self) -> str:
        if self.order_id:
            target = f"order:{self.order_id}"
        else:
            target = f"sale:{self.sale_id}"
        return f"{self.get_kind_display()} {self.amount} ({target})"


# Удобный алиас для сумм в сервисах (CS-13).
ZERO_MONEY = Decimal("0.00")
