from django.urls import path

from apps.common.views import CompanySettingsView

urlpatterns = [
    path("company-settings/", CompanySettingsView.as_view(), name="company-settings"),
]
