from django.conf import settings
from django.db import models


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField("Создано", auto_now_add=True)
    updated_at = models.DateTimeField("Обновлено", auto_now=True)

    class Meta:
        abstract = True


class DocumentModel(TimeStampedModel):
    """Base for accounting documents in later layers."""

    date = models.DateField("Дата")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="%(class)s_created",
        verbose_name="Автор",
    )
    comment = models.TextField("Комментарий", blank=True, default="")

    class Meta:
        abstract = True
