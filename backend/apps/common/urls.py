from django.urls import path

from apps.common.search_views import GlobalSearchView
from apps.common.views import CompanySettingsView

urlpatterns = [
    path("global-search/", GlobalSearchView.as_view(), name="global-search"),
    path("company-settings/", CompanySettingsView.as_view(), name="company-settings"),
]
