from django.urls import path

from apps.reports.views import DashboardReportView, NamedReportView

urlpatterns = [
    path("reports/dashboard/", DashboardReportView.as_view(), name="reports-dashboard"),
    path("reports/<slug:name>/", NamedReportView.as_view(), name="reports-named"),
]
