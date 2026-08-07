from decimal import Decimal

from django.db import models
from django.db.models import Q

from apps.common.models import DocumentModel, TimeStampedModel
from apps.warehouse.models import LotCondition

# TODO(слой 11): Teardown, TeardownItem.


class PurchaseStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведена"
    VOIDED = "voided", "Отменена"


class SaleStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведена"
    VOIDED = "voided", "Отменена"


class Supplier(TimeStampedModel):
    name = models.CharField("Наименование", max_length=255)
    phone = models.CharField("Телефон", max_length=32, blank=True, default="")
    contact_person = models.CharField("Контактное лицо", max_length=255, blank=True, default="")
    note = models.TextField("Комментарий", blank=True, default="")
    is_active = models.BooleanField("Активен", default=True)

    class Meta:
        verbose_name = "Поставщик"
        verbose_name_plural = "Поставщики"
        ordering = ("name",)
        indexes = [
            models.Index(fields=["name"], name="trade_supplier_name_idx"),
            models.Index(fields=["phone"], name="trade_supplier_phone_idx"),
        ]

    def __str__(self) -> str:
        return self.name


class Purchase(DocumentModel):
    """Закупка у поставщика. Черновик не влияет на учёт (AR-07)."""

    supplier = models.ForeignKey(
        Supplier,
        on_delete=models.PROTECT,
        related_name="purchases",
        verbose_name="Поставщик",
    )
    document_number = models.CharField(
        "Номер документа поставщика",
        max_length=64,
        blank=True,
        default="",
    )
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=PurchaseStatus.choices,
        default=PurchaseStatus.DRAFT,
    )
    cash_transaction = models.ForeignKey(
        "finance.CashTransaction",
        on_delete=models.PROTECT,
        related_name="purchases",
        verbose_name="Кассовая операция",
        null=True,
        blank=True,
    )
    posted_at = models.DateTimeField("Проведена", null=True, blank=True)
    voided_at = models.DateTimeField("Отменена", null=True, blank=True)

    class Meta:
        verbose_name = "Закупка"
        verbose_name_plural = "Закупки"
        ordering = ("-date", "-id")
        permissions = [
            ("void_document", "Может отменять проведённые документы"),
        ]
        indexes = [
            models.Index(fields=["status", "date"], name="trade_purch_status_date_idx"),
            models.Index(fields=["supplier", "date"], name="trade_purch_suppl_date_idx"),
        ]

    def __str__(self) -> str:
        return f"Закупка #{self.pk} ({self.supplier})"


class PurchaseItem(TimeStampedModel):
    purchase = models.ForeignKey(
        Purchase,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Закупка",
    )
    part = models.ForeignKey(
        "warehouse.Part",
        on_delete=models.PROTECT,
        related_name="purchase_items",
        verbose_name="Номенклатура",
    )
    condition = models.CharField(
        "Состояние",
        max_length=32,
        choices=LotCondition.choices,
        default=LotCondition.NEW,
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
    )
    unit_cost = models.DecimalField(
        "Себестоимость единицы",
        max_digits=12,
        decimal_places=2,
    )
    sale_price = models.DecimalField(
        "Цена продажи",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    reserved_for_order = models.ForeignKey(
        "orders.RepairOrder",
        on_delete=models.PROTECT,
        related_name="reserved_purchase_items",
        verbose_name="Заказ-наряд",
        null=True,
        blank=True,
    )
    lot = models.OneToOneField(
        "warehouse.StockLot",
        on_delete=models.PROTECT,
        related_name="purchase_item",
        verbose_name="Партия",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Позиция закупки"
        verbose_name_plural = "Позиции закупки"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="trade_purchaseitem_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name="trade_purchaseitem_unit_cost_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(sale_price__isnull=True) | Q(sale_price__gte=0),
                name="trade_purchaseitem_sale_price_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Закупка {self.purchase_id}: {self.part}"

    @property
    def line_total(self) -> Decimal:
        return self.quantity * self.unit_cost


class Sale(DocumentModel):
    """Розничная продажа запчастей. Черновик не влияет на учёт (AR-07)."""

    number = models.CharField("Номер", max_length=16, unique=True)
    client = models.ForeignKey(
        "clients.Client",
        on_delete=models.PROTECT,
        related_name="sales",
        verbose_name="Клиент",
        null=True,
        blank=True,
    )
    discount = models.DecimalField(
        "Скидка",
        max_digits=12,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=SaleStatus.choices,
        default=SaleStatus.DRAFT,
    )
    posted_at = models.DateTimeField("Проведена", null=True, blank=True)
    voided_at = models.DateTimeField("Отменена", null=True, blank=True)

    class Meta:
        verbose_name = "Продажа"
        verbose_name_plural = "Продажи"
        ordering = ("-date", "-id")
        indexes = [
            models.Index(fields=["status", "date"], name="trade_sale_status_date_idx"),
            models.Index(fields=["client", "date"], name="trade_sale_client_date_idx"),
            models.Index(fields=["number"], name="trade_sale_number_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(discount__gte=0),
                name="trade_sale_discount_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Продажа {self.number}"


class SaleItem(TimeStampedModel):
    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Продажа",
    )
    lot = models.ForeignKey(
        "warehouse.StockLot",
        on_delete=models.PROTECT,
        related_name="sale_items",
        verbose_name="Партия",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
    )
    price = models.DecimalField(
        "Цена продажи",
        max_digits=12,
        decimal_places=2,
    )
    # Фиксируется при проведении (BR-35); в черновике может быть пусто.
    unit_cost = models.DecimalField(
        "Себестоимость единицы",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Позиция продажи"
        verbose_name_plural = "Позиции продажи"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="trade_saleitem_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(price__gte=0),
                name="trade_saleitem_price_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__isnull=True) | Q(unit_cost__gte=0),
                name="trade_saleitem_unit_cost_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Продажа {self.sale_id}: партия {self.lot_id}"


class SaleReturn(DocumentModel):
    """Возврат от покупателя по проведённой продаже (BR-36)."""

    sale = models.ForeignKey(
        Sale,
        on_delete=models.PROTECT,
        related_name="returns",
        verbose_name="Продажа",
    )

    class Meta:
        verbose_name = "Возврат продажи"
        verbose_name_plural = "Возвраты продаж"
        ordering = ("-date", "-id")

    def __str__(self) -> str:
        return f"Возврат продажи {self.sale.number} #{self.pk}"


class SaleReturnItem(TimeStampedModel):
    sale_return = models.ForeignKey(
        SaleReturn,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Возврат",
    )
    sale_item = models.ForeignKey(
        SaleItem,
        on_delete=models.PROTECT,
        related_name="return_items",
        verbose_name="Позиция продажи",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
    )
    # Снимок себестоимости списания из исходной позиции (BR-36).
    unit_cost = models.DecimalField(
        "Себестоимость единицы",
        max_digits=12,
        decimal_places=2,
    )

    class Meta:
        verbose_name = "Позиция возврата продажи"
        verbose_name_plural = "Позиции возврата продажи"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="trade_salereturnitem_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(unit_cost__gte=0),
                name="trade_salereturnitem_unit_cost_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Возврат {self.sale_return_id}: позиция {self.sale_item_id}"
