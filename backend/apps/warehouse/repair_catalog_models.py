from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.common.models import TimeStampedModel


class AlternativeStatus(models.TextChoices):
    CANDIDATE = "candidate", "Кандидат"
    CONDITIONAL = "conditional", "Условная замена"
    VERIFIED = "verified", "Подтверждён"
    REJECTED = "rejected", "Отклонён"


class PartAlternative(TimeStampedModel):
    part = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, related_name="alternatives"
    )
    replacement = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, related_name="replacement_for"
    )
    board = models.ForeignKey(
        "equipment.BoardRevision", on_delete=models.PROTECT, null=True, related_name="alternatives"
    )
    status = models.CharField(max_length=16, choices=AlternativeStatus.choices)
    source = models.CharField(max_length=255)
    conditions = models.CharField(max_length=1000, blank=True)
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="alternatives"
    )

    class Meta:
        verbose_name = "Аналог запчасти"
        verbose_name_plural = "Аналоги запчастей"
        ordering = ("replacement_id", "board_id", "pk")
        constraints = [
            models.CheckConstraint(
                condition=~Q(part=F("replacement")), name="alternative_different_parts"
            ),
            models.UniqueConstraint(
                fields=("part", "replacement", "board"), name="alternative_board_unique"
            ),
            models.UniqueConstraint(
                fields=("part", "replacement"),
                condition=Q(board__isnull=True),
                name="alternative_global_unique",
            ),
            models.CheckConstraint(
                condition=Q(status__in=AlternativeStatus.values), name="alternative_valid_status"
            ),
        ]

    def __str__(self):
        return f"{self.part_id} → {self.replacement_id}"


class RepairKit(models.Model):
    code = models.SlugField(max_length=48)
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=128)
    board = models.ForeignKey(
        "equipment.BoardRevision", on_delete=models.PROTECT, null=True, related_name="repair_kits"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="repair_kits"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Комплект ремонта"
        verbose_name_plural = "Комплекты ремонта"
        ordering = ("code", "-version")
        constraints = [
            models.UniqueConstraint(fields=("code", "version"), name="repair_kit_version_unique"),
            models.CheckConstraint(condition=Q(version__gt=0), name="repair_kit_version_positive"),
        ]

    def __str__(self):
        return f"{self.code} · {self.version}"


class RepairKitItem(models.Model):
    kit = models.ForeignKey(RepairKit, on_delete=models.PROTECT, related_name="items")
    part = models.ForeignKey(
        "warehouse.Part", on_delete=models.PROTECT, related_name="repair_kit_items"
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=3)

    class Meta:
        verbose_name = "Позиция комплекта ремонта"
        verbose_name_plural = "Позиции комплекта ремонта"
        ordering = ("pk",)
        constraints = [
            models.UniqueConstraint(fields=("kit", "part"), name="repair_kit_part_unique"),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="repair_kit_quantity_positive"
            ),
        ]

    def __str__(self):
        return f"{self.kit_id} · {self.part_id}"
