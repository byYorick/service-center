from django.apps import AppConfig


class LoanersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.loaners"
    label = "loaners"
    verbose_name = "Подменный фонд"
