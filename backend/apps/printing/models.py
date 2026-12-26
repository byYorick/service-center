from django.conf import settings
from django.db import models

from apps.common.models import TimeStampedModel


class LabelTemplate(models.TextChoices):
    ORDER = "order", "Заказ-наряд"
    LOT = "lot", "Партия"
    LOANER_ITEM = "loaner_item", "Подменная единица"
    WAREHOUSE = "warehouse", "Склад"
    LOCATION = "location", "Место хранения"


TEST_LABEL = "test"
PART_LABEL = "part"


class PrintJobStatus(models.TextChoices):
    QUEUED = "queued", "В очереди"
    PRINTED = "printed", "Напечатано"
    FAILED = "failed", "Ошибка"


class PrintJob(TimeStampedModel):
    """Задание печати этикетки (BR-42)."""

    template = models.CharField(
        "Шаблон",
        max_length=32,
        choices=[
            *LabelTemplate.choices,
            (TEST_LABEL, "Тестовая этикетка"),
            (PART_LABEL, "Номенклатура"),
        ],
    )
    object_ref = models.CharField(
        "Объект",
        max_length=128,
        help_text="шаблон:id, например lot:12",
    )
    snapshot = models.BinaryField(null=True, editable=False)
    part_lines = models.JSONField("Строки этикетки для повтора", null=True, blank=True)
    payload_size = models.PositiveIntegerField("Размер данных, байт", default=0)
    copies = models.PositiveSmallIntegerField("Копий", default=1)
    status = models.CharField(
        "Статус",
        max_length=16,
        choices=PrintJobStatus.choices,
        default=PrintJobStatus.QUEUED,
    )
    error = models.TextField("Ошибка", blank=True, default="")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="print_jobs",
        verbose_name="Пользователь",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Задание печати"
        verbose_name_plural = "Задания печати"
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["status", "created_at"], name="printing_job_status_created"),
            models.Index(fields=["object_ref"], name="printing_job_object_ref"),
        ]

    def __str__(self) -> str:
        return f"{self.template}:{self.object_ref} [{self.status}]"


class LabelPrinterSettings(models.Model):
    """Параметры единственного серверного принтера TSPL."""

    mode = models.CharField(max_length=8, default="printer")
    speed = models.PositiveSmallIntegerField(default=3)
    density = models.PositiveSmallIntegerField(default=8)


class SharedLayout(TimeStampedModel):
    purpose = models.CharField(max_length=12)
    category = models.ForeignKey("warehouse.PartCategory", on_delete=models.CASCADE)
    media = models.CharField(max_length=8)
    lines = models.JSONField()
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("purpose", "category", "media"), name="shared_layout_key"
            )
        ]
