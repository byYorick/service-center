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


class CompanySettings(TimeStampedModel):
    """Единственная запись с реквизитами организации для печатных форм (AR-18)."""

    name = models.CharField("Наименование", max_length=255)
    phone = models.CharField("Телефон", max_length=32, blank=True, default="")
    address = models.CharField("Адрес", max_length=512, blank=True, default="")
    storage_terms = models.TextField(
        "Условия хранения оборудования",
        blank=True,
        default="",
    )
    default_warranty_days = models.PositiveIntegerField(
        "Срок гарантии по умолчанию, дней",
        default=30,
    )
    loaner_obligations_text = models.TextField(
        "Обязательства при выдаче подмены",
        blank=True,
        default="",
    )

    class Meta:
        verbose_name = "Настройки организации"
        verbose_name_plural = "Настройки организации"

    def __str__(self) -> str:
        return self.name

    @classmethod
    def get_solo(cls) -> "CompanySettings":
        """Единственная запись настроек (создаёт при отсутствии)."""
        from apps.common.services.company_settings import get_company_settings

        return get_company_settings()
