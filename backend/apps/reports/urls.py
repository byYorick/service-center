from django.urls import path

from apps.reports.electronics_views import ElectronicsReportView
from apps.reports.views import DashboardReportView, NamedReportView

urlpatterns = [
    path("reports/electronics/", ElectronicsReportView.as_view(), name="reports-electronics"),
    path("reports/dashboard/", DashboardReportView.as_view(), name="reports-dashboard"),
    path("reports/<slug:name>/", NamedReportView.as_view(), name="reports-named"),
]
