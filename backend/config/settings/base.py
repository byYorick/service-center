import os
from datetime import timedelta
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost"]),
    TIME_ZONE=(str, "Europe/Moscow"),
    COMPANY_NAME=(str, "Сервисный центр"),
    COMPANY_PHONE=(str, ""),
    COMPANY_ADDRESS=(str, ""),
    LABEL_PRINTER_DEVICE=(str, "/dev/usb/lp0"),
    LABEL_PRINTER_TIMEOUT=(float, 5.0),
)

_env_file = BASE_DIR.parent / ".env"
if os.getenv("DJANGO_SETTINGS_MODULE") != "config.settings.windows" and _env_file.is_file():
    environ.Env.read_env(_env_file)

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")
OCR_TESSERACT_BIN = env("OCR_TESSERACT_BIN", default="")

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "django_filters",
    "drf_spectacular",
    "apps.common",
    "apps.accounts",
    "apps.clients",
    "apps.equipment",
    "apps.diagnostics",
    "apps.quality",
    "apps.knowledge",
    "apps.warehouse",
    "apps.trade",
    "apps.orders",
    "apps.loaners",
    "apps.finance",
    "apps.printing",
    "apps.documents",
    "apps.reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.common.security.security_headers",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

DATABASES = {
    "default": env.db("DATABASE_URL"),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru"
TIME_ZONE = env("TIME_ZONE")
USE_I18N = True
USE_TZ = True
# AR-20: store UTC in DB; TIME_ZONE is for display.

DECIMAL_SEPARATOR = ","
USE_THOUSAND_SEPARATOR = True
THOUSAND_SEPARATOR = " "
NUMBER_GROUPING = 3

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_USER_MODEL = "accounts.User"

COMPANY_NAME = env("COMPANY_NAME")
COMPANY_PHONE = env("COMPANY_PHONE")
COMPANY_ADDRESS = env("COMPANY_ADDRESS")
LABEL_PRINTER_DEVICE = env("LABEL_PRINTER_DEVICE")
LABEL_PRINTER_TIMEOUT = env("LABEL_PRINTER_TIMEOUT")

LOG_LEVEL = env("LOG_LEVEL", default="INFO")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "structured": {
            "format": ("%(asctime)s %(levelname)s logger=%(name)s process=%(process)d %(message)s"),
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "structured",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        "apps": {
            "handlers": ["console"],
            "level": LOG_LEVEL,
            "propagate": False,
        },
        "apps.security": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "apps.business": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.common.pagination.StandardPagination",
    "PAGE_SIZE": 25,
    "EXCEPTION_HANDLER": "apps.common.exceptions.custom_exception_handler",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "COALESCE_DECIMAL_TO_STRING": True,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Service Center API",
    "DESCRIPTION": "API учётной системы сервис-центра",
    "VERSION": "v1",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "AlternativeStatusEnum": "apps.warehouse.repair_catalog_models.AlternativeStatus",
        "AttachmentKindEnum": "apps.diagnostics.models.AttachmentKind",
        "CaptureSourceEnum": "apps.diagnostics.models.CaptureSource",
        "LotSourceEnum": "apps.warehouse.models.LotSource",
        "CaseFileKindEnum": "apps.knowledge.models.CaseFileKind",
        "ClientKindEnum": "apps.clients.models.ClientKind",
        "ClientReceiptStatusEnum": "apps.warehouse.models.ClientReceiptStatus",
        "DocumentStatusEnum": "apps.trade.models.PurchaseStatus",
        "InventoryStatusEnum": "apps.warehouse.models.InventoryStatus",
        "LabelTemplateEnum": "apps.printing.models.LabelTemplate",
        "LoanerItemStateEnum": "apps.loaners.models.LoanerItemState",
        "LoanerRepairStatusEnum": "apps.loaners.models.LoanerRepairStatus",
        "LotConditionEnum": "apps.warehouse.models.LotCondition",
        "MovementKindEnum": "apps.warehouse.models.MovementKind",
        "OfferCurrencyEnum": "apps.trade.models.OfferCurrency",
        "OrderStatusEnum": "apps.orders.models.OrderStatus",
        "PaymentKindEnum": "apps.finance.models.PaymentKind",
        "StorageLocationKindEnum": "apps.warehouse.models.StorageLocationKind",
        "RoleEnum": "apps.accounts.roles.RoleName",
        "ComponentParameterKindEnum": "apps.warehouse.component_models.ParameterKind",
    },
}

SIMPLE_JWT = {
    "CHECK_REVOKE_TOKEN": True,
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=12),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": True,
    "UPDATE_LAST_LOGIN": False,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
}
