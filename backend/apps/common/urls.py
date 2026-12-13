from django.urls import path

from apps.common.document_import_views import OperationsImportTemplateView, OperationsImportView
from apps.common.search_views import GlobalSearchView
from apps.common.views import CompanySettingsView

urlpatterns = [
    path("document-imports/", OperationsImportView.as_view(), name="document-imports"),
    path(
        "document-imports/template/",
        OperationsImportTemplateView.as_view(),
        name="document-import-template",
    ),
    path("global-search/", GlobalSearchView.as_view(), name="global-search"),
    path("company-settings/", CompanySettingsView.as_view(), name="company-settings"),
]
