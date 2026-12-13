from django.urls import path

from apps.knowledge.views import (
    CaseFileDownloadView,
    CaseFileUploadView,
    CaseRevisionActionView,
    CaseRevisionView,
    RepairCaseListView,
    RepairCasePublishView,
)

urlpatterns = [
    path(
        "repair-cases/<int:case_id>/revisions/", CaseRevisionView.as_view(), name="case-revisions"
    ),
    path(
        "repair-cases/<int:case_id>/revisions/<int:revision_id>/state/",
        CaseRevisionActionView.as_view(),
        name="case-revision-state",
    ),
    path(
        "repair-cases/<int:case_id>/revisions/<int:revision_id>/files/",
        CaseFileUploadView.as_view(),
        name="case-file-upload",
    ),
    path(
        "repair-cases/<int:case_id>/revisions/<int:revision_id>/files/<int:file_id>/download/",
        CaseFileDownloadView.as_view(),
        name="case-file-download",
    ),
    path("repair-cases/", RepairCaseListView.as_view(), name="repair-cases"),
    path(
        "orders/<int:order_id>/repair-case/",
        RepairCasePublishView.as_view(),
        name="order-repair-case",
    ),
]
