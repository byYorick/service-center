from decimal import Decimal

from django.db import models
from django.db.models import Q

from apps.common.models import DocumentModel, TimeStampedModel
from apps.warehouse.models import LotCondition


class PurchaseStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведена"
    VOIDED = "voided", "Отменена"


class SaleStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведена"
    VOIDED = "voided", "Отменена"


class TeardownStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    POSTED = "posted", "Проведена"
    VOIDED = "voided", "Отменена"


class Supplier(TimeStampedModel):
    name = models.CharField("Наименование", max_length=255)
    phone = models.CharField("Телефон", max_length=32, blank=True, default="")
    contact_person = models.CharField("Контактное лицо", max_length=255, blank=True, default="")
    website = models.URLField("Сайт", max_length=500, blank=True, default="")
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


class OfferCurrency(models.TextChoices):
    RUB = "RUB", "Рубли"
    USD = "USD", "Доллары США"
    EUR = "EUR", "Евро"
    CNY = "CNY", "Юани"


class SupplierOffer(TimeStampedModel):
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="offers")
    part = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, related_name="supplier_offers"
    )
    vendor_sku = models.CharField(max_length=128)
    url = models.URLField(max_length=500, blank=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    delivery_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(
        max_length=3, choices=OfferCurrency.choices, default=OfferCurrency.RUB
    )
    pack_size = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    minimum_quantity = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    order_multiple = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    available_quantity = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    lead_days = models.PositiveSmallIntegerField(null=True, blank=True)
    observed_at = models.DateTimeField()
    valid_until = models.DateField()
    source = models.CharField(max_length=255)

    class Meta:
        ordering = ("supplier__name", "vendor_sku", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("supplier", "vendor_sku"), name="trade_offer_vendor_sku"
            ),
            models.CheckConstraint(
                condition=models.Q(
                    unit_price__gte=0,
                    delivery_cost__gte=0,
                    pack_size__gt=0,
                    minimum_quantity__gt=0,
                    order_multiple__gt=0,
                    available_quantity__gte=0,
                ),
                name="trade_offer_valid_quantities",
            ),
        ]


class PurchaseRequestStatus(models.TextChoices):
    DRAFT = "draft", "Черновик"
    CONFIRMED = "confirmed", "Подтверждена"
    CANCELLED = "cancelled", "Отменена"


class PurchaseRequest(DocumentModel):
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name="purchase_requests"
    )
    expected_on = models.DateField()
    status = models.CharField(
        max_length=12, choices=PurchaseRequestStatus.choices, default=PurchaseRequestStatus.DRAFT
    )
    confirmed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-date", "-id")
        indexes = [
            models.Index(fields=("status", "expected_on"), name="trade_request_expected_idx")
        ]


class PurchaseRequestItem(TimeStampedModel):
    request = models.ForeignKey(PurchaseRequest, on_delete=models.PROTECT, related_name="items")
    part = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, related_name="purchase_request_items"
    )
    requirement = models.ForeignKey(
        "orders.RepairPartRequirement",
        on_delete=models.PROTECT,
        related_name="purchase_request_items",
        null=True,
        blank=True,
    )
    offer = models.ForeignKey(SupplierOffer, on_delete=models.PROTECT, null=True, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    coverage = models.DecimalField(max_digits=12, decimal_places=3, default=0)
    quoted_price = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    quoted_currency = models.CharField(max_length=3, choices=OfferCurrency.choices, blank=True)

    class Meta:
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    quantity__gt=0, coverage__gte=0, coverage__lte=models.F("quantity")
                ),
                name="trade_request_item_quantity",
            ),
        ]


class Purchase(DocumentModel):
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    freight = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    carrier_cost = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    payment_review = models.BooleanField(default=False)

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
    void_reason = models.CharField("Причина отмены", max_length=500, blank=True, default="")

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
    pack_size = models.DecimalField(
        "Количество в упаковке", max_digits=12, decimal_places=3, null=True, blank=True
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
    request_item = models.ForeignKey(
        PurchaseRequestItem,
        on_delete=models.PROTECT,
        related_name="receipt_items",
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


class PurchaseItemPlacement(TimeStampedModel):
    """Плановое размещение позиции черновика закупки по адресу склада."""

    purchase_item = models.ForeignKey(
        PurchaseItem,
        on_delete=models.CASCADE,
        related_name="placements",
        verbose_name="Позиция закупки",
    )
    location = models.ForeignKey(
        "warehouse.StorageLocation",
        on_delete=models.PROTECT,
        related_name="purchase_placements",
        verbose_name="Место хранения",
    )
    quantity = models.DecimalField("Количество", max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "Размещение позиции закупки"
        verbose_name_plural = "Размещения позиций закупки"
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=("purchase_item", "location"),
                name="trade_purchaseitemplacement_item_location",
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="trade_purchaseitemplacement_quantity_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.purchase_item_id}: {self.location_id} × {self.quantity}"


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


class Teardown(DocumentModel):
    """Разборка донора на запчасти с распределением себестоимости (BR-37, BR-38)."""

    source_lot = models.ForeignKey(
        "warehouse.StockLot",
        on_delete=models.PROTECT,
        related_name="teardowns_as_source",
        verbose_name="Партия-донор",
        null=True,
        blank=True,
    )
    source_loaner_item = models.ForeignKey(
        "loaners.LoanerItem",
        on_delete=models.PROTECT,
        related_name="teardowns_as_source",
        verbose_name="Подменная единица-донор",
        null=True,
        blank=True,
    )
    source_cost = models.DecimalField(
        "Себестоимость донора",
        max_digits=12,
        decimal_places=2,
    )
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=TeardownStatus.choices,
        default=TeardownStatus.DRAFT,
    )
    posted_at = models.DateTimeField("Проведена", null=True, blank=True)
    voided_at = models.DateTimeField("Отменена", null=True, blank=True)

    class Meta:
        verbose_name = "Разборка"
        verbose_name_plural = "Разборки"
        ordering = ("-date", "-id")
        permissions = [
            ("void_document", "Может отменять проведённые документы"),
        ]
        indexes = [
            # Список разборок по статусу и периоду.
            models.Index(fields=["status", "date"], name="trade_teardown_status_date_idx"),
            models.Index(fields=["source_lot"], name="trade_teardown_source_lot_idx"),
            models.Index(
                fields=["source_loaner_item"],
                name="trade_teardown_src_loaner_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(source_cost__gte=0),
                name="trade_teardown_source_cost_non_negative",
            ),
            # XOR: ровно один источник — партия или подменная единица.
            models.CheckConstraint(
                condition=(
                    Q(source_lot__isnull=False, source_loaner_item__isnull=True)
                    | Q(source_lot__isnull=True, source_loaner_item__isnull=False)
                ),
                name="trade_teardown_source_xor",
            ),
        ]

    def __str__(self) -> str:
        return f"Разборка #{self.pk}"


class TeardownItem(TimeStampedModel):
    teardown = models.ForeignKey(
        Teardown,
        on_delete=models.PROTECT,
        related_name="items",
        verbose_name="Разборка",
    )
    part = models.ForeignKey(
        "warehouse.Part",
        on_delete=models.PROTECT,
        related_name="teardown_items",
        verbose_name="Номенклатура",
    )
    quantity = models.DecimalField(
        "Количество",
        max_digits=12,
        decimal_places=3,
    )
    estimated_value = models.DecimalField(
        "Оценка стоимости",
        max_digits=12,
        decimal_places=2,
    )
    # Заполняется при проведении (BR-37).
    allocated_cost = models.DecimalField(
        "Распределённая себестоимость",
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    lot = models.OneToOneField(
        "warehouse.StockLot",
        on_delete=models.PROTECT,
        related_name="teardown_item",
        verbose_name="Созданная партия",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Позиция разборки"
        verbose_name_plural = "Позиции разборки"
        ordering = ("id",)
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0),
                name="trade_teardownitem_quantity_positive",
            ),
            models.CheckConstraint(
                condition=Q(estimated_value__gte=0),
                name="trade_teardownitem_estimated_value_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(allocated_cost__isnull=True) | Q(allocated_cost__gte=0),
                name="trade_teardownitem_allocated_cost_non_negative",
            ),
        ]

    def __str__(self) -> str:
        return f"Разборка {self.teardown_id}: {self.part}"
