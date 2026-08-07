from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.loaners.views import (
    LoanerIssueViewSet,
    LoanerItemViewSet,
    LoanerRepairViewSet,
    LoanersOnHandReportView,
)

router = DefaultRouter()
router.register("loaner-items", LoanerItemViewSet, basename="loaner-item")
router.register("loaner-issues", LoanerIssueViewSet, basename="loaner-issue")
router.register("loaner-repairs", LoanerRepairViewSet, basename="loaner-repair")

urlpatterns = [
    path(
        "reports/loaners-on-hand/",
        LoanersOnHandReportView.as_view(),
        name="report-loaners-on-hand",
    ),
    path("", include(router.urls)),
]
