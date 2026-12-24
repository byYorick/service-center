from django.urls import path

from apps.diagnostics import views

urlpatterns = [
    path(
        "orders/<int:order_id>/diagnostics/", views.JournalView.as_view(), name="order-diagnostics"
    ),
    path(
        "orders/<int:order_id>/diagnostics/templates/",
        views.DiagnosticTemplatesView.as_view(),
        name="diagnostic-templates",
    ),
    path(
        "orders/<int:order_id>/diagnostics/addendum/",
        views.JournalAddendumView.as_view(),
        name="diagnostic-addendum",
    ),
    path(
        "orders/<int:order_id>/diagnostics/<int:entry_id>/versions/",
        views.JournalVersionsView.as_view(),
        name="diagnostic-versions",
    ),
    path(
        "orders/<int:order_id>/estimate-changes/",
        views.EstimateChangeView.as_view(),
        name="order-estimate-changes",
    ),
    path("orders/<int:order_id>/approvals/", views.ApprovalView.as_view(), name="order-approvals"),
    path(
        "orders/<int:order_id>/attachments/",
        views.OrderAttachmentsView.as_view(),
        name="order-attachments",
    ),
    path(
        "orders/<int:order_id>/attachments/<int:attachment_id>/download/",
        views.OrderAttachmentDownloadView.as_view(),
        name="order-attachment-download",
    ),
]
