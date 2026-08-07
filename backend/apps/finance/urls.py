from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.finance.views import CashTransactionViewSet, cash_shift_report

router = DefaultRouter()
router.register("cash", CashTransactionViewSet, basename="cash")

urlpatterns = [
    path("", include(router.urls)),
    path("reports/cash-shift/", cash_shift_report, name="cash-shift-report"),
]
