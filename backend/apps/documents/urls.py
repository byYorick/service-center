from django.urls import path

from apps.documents.views import DocumentPdfView, DocumentPrintView, SuggestedDocumentView

urlpatterns = [
    path(
        "documents/suggested/",
        SuggestedDocumentView.as_view(),
        name="documents-suggested",
    ),
    path(
        "documents/<str:document_type>/<int:object_id>/print/",
        DocumentPrintView.as_view(),
        name="documents-print",
    ),
    path(
        "documents/<str:document_type>/<int:object_id>.pdf",
        DocumentPdfView.as_view(),
        name="documents-pdf",
    ),
]
