from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Сотрудник сервис-центра. Роль задаётся группой, не отдельным полем."""

    full_name = models.CharField("ФИО", max_length=255, blank=True, default="")
    phone = models.CharField("Телефон", max_length=32, blank=True, default="")

    class Meta:
        verbose_name = "Сотрудник"
        verbose_name_plural = "Сотрудники"
        ordering = ("username",)

    def __str__(self) -> str:
        return self.full_name or self.username
