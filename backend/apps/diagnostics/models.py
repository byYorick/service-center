from django.conf import settings
from django.db import models


class EntryKind(models.TextChoices):
    HYPOTHESIS = "hypothesis", "Гипотеза"
    CHECK = "check", "Проверка"
    CAUSE = "cause", "Подтверждённая причина"
    ACTION = "action", "Выполненное действие"
    CONCLUSION = "conclusion", "Техническое заключение"
    ADDENDUM = "addendum", "Дополнение после выдачи"


class DiagnosticResult(models.TextChoices):
    RECORDED = "recorded", "Зафиксировано"
    PASS = "pass", "Успешно"
    FAIL = "fail", "Неуспешно"
    INCONCLUSIVE = "inconclusive", "Недостаточно данных"


class DiagnosticTemplate(models.Model):
    code = models.SlugField(max_length=48)
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=128)
    equipment_kind = models.CharField(max_length=128, blank=True)
    check_type = models.CharField(max_length=128, blank=True)
    conditions = models.CharField(max_length=500, blank=True)
    reference = models.CharField(max_length=500, blank=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name", "code", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("code", "version"), name="diagnostic_template_version_unique"
            ),
        ]


class DiagnosticEntry(models.Model):
    order = models.ForeignKey(
        "orders.RepairOrder",
        on_delete=models.PROTECT,
        related_name="diagnostic_entries",
    )
    kind = models.CharField(max_length=16, choices=EntryKind.choices)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-id",)


class DiagnosticRevision(models.Model):
    entry = models.ForeignKey(DiagnosticEntry, on_delete=models.PROTECT, related_name="revisions")
    version = models.PositiveIntegerField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    part = models.ForeignKey("warehouse.Part", on_delete=models.PROTECT, null=True, blank=True)
    template = models.ForeignKey(
        DiagnosticTemplate, on_delete=models.PROTECT, null=True, blank=True
    )
    functional_block = models.CharField(max_length=128, blank=True)
    position = models.CharField(max_length=64, blank=True)
    check_type = models.CharField(max_length=128, blank=True)
    conditions = models.CharField(max_length=500, blank=True)
    reference = models.CharField(max_length=500, blank=True)
    result = models.CharField(
        max_length=16, choices=DiagnosticResult.choices, default=DiagnosticResult.RECORDED
    )
    text = models.TextField()
    reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(
                fields=("entry", "version"), name="diagnostic_entry_version_unique"
            ),
        ]


class Measurement(models.Model):
    revision = models.ForeignKey(
        DiagnosticRevision, on_delete=models.PROTECT, related_name="measurements"
    )
    name = models.CharField(max_length=128)
    actual = models.DecimalField(max_digits=18, decimal_places=6, null=True, blank=True)
    unit = models.CharField(max_length=32, blank=True)
    expected = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("pk",)


class ApprovalDecision(models.TextChoices):
    REQUESTED = "requested", "Запрошено"
    APPROVED = "approved", "Согласовано"
    DECLINED = "declined", "Отказ клиента"


class ApprovalChannel(models.TextChoices):
    PHONE = "phone", "Телефон"
    SOCIAL = "social", "Соцсети"
    IN_PERSON = "in_person", "Лично"
    WITHOUT_APPROVAL = "without_approval", "Без согласования"


class RepairApproval(models.Model):
    order = models.ForeignKey(
        "orders.RepairOrder", on_delete=models.PROTECT, related_name="approvals"
    )
    quote = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True)
    decision = models.CharField(max_length=12, choices=ApprovalDecision.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    channel_kind = models.CharField(
        max_length=32, choices=ApprovalChannel.choices, blank=True, default=""
    )
    channel = models.CharField(max_length=255, blank=True, default="")
    comment = models.CharField(max_length=500, blank=True, default="")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-id",)
        constraints = [
            models.UniqueConstraint(fields=("quote",), name="diagnostic_quote_one_decision"),
            models.CheckConstraint(
                condition=(
                    models.Q(decision="requested", quote__isnull=True)
                    | models.Q(decision__in=("approved", "declined"), quote__isnull=False)
                ),
                name="diagnostic_quote_decision_parent",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gte=0), name="diagnostic_quote_nonnegative"
            ),
        ]


class AttachmentKind(models.TextChoices):
    INTAKE = "intake", "Фото приёмки"
    DIAGNOSTIC = "diagnostic", "Материал диагностики"
    REPAIR = "repair", "Материал ремонта"
    QUALITY = "quality", "Материал испытаний"
    DOCUMENT = "document", "Документ заказа"


class CaptureSource(models.TextChoices):
    WEBCAM = "webcam", "Веб-камера"
    MICROSCOPE = "microscope", "USB-микроскоп"
    THERMAL = "thermal", "Тепловизор"


class OrderAttachment(models.Model):
    order = models.ForeignKey(
        "orders.RepairOrder", on_delete=models.PROTECT, related_name="technical_attachments"
    )
    revision = models.ForeignKey(
        DiagnosticRevision,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="attachments",
    )
    protocol = models.ForeignKey(
        "quality.TestProtocol",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="attachments",
    )
    cycle = models.ForeignKey(
        "orders.StatusChange",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="quality_attachments",
    )
    kind = models.CharField(max_length=16, choices=AttachmentKind.choices)
    source = models.CharField(max_length=16, choices=CaptureSource.choices, blank=True, default="")
    item_code = models.SlugField(max_length=48, blank=True, default="")
    filename = models.CharField(max_length=180)
    storage_key = models.UUIDField(unique=True, editable=False)
    mime_type = models.CharField(max_length=32)
    size = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    version = models.PositiveIntegerField()
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-id",)
        constraints = [
            models.UniqueConstraint(
                fields=("order", "filename", "version"), name="order_attachment_version_unique"
            ),
        ]


class EstimateChange(models.Model):
    order = models.ForeignKey(
        "orders.RepairOrder", on_delete=models.PROTECT, related_name="estimate_changes"
    )
    previous = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-id",)
