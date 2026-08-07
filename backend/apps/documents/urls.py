from django.urls import path

from apps.documents.views import DocumentPdfView, SuggestedDocumentView

urlpatterns = [
    path(
        "documents/suggested/",
        SuggestedDocumentView.as_view(),
        name="documents-suggested",
    ),
    path(
        "documents/<str:document_type>/<int:object_id>.pdf",
        DocumentPdfView.as_view(),
        name="documents-pdf",
    ),
]
