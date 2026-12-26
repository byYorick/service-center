from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.printing.views import (
    DocumentPrinterTestView,
    DocumentPrinterView,
    LabelPreviewView,
    LabelPrintBatchView,
    LabelPrintView,
    PartLabelPreviewView,
    PartLabelPrintView,
    PrinterGapDetectView,
    PrinterSelfTestView,
    PrinterSettingsView,
    PrinterTestLabelView,
    PrintJobViewSet,
    ScanView,
    SharedLayoutsView,
)

router = DefaultRouter()
router.register("print-jobs", PrintJobViewSet, basename="print-job")

urlpatterns = [
    path("labels/layouts/", SharedLayoutsView.as_view()),
    path(
        "labels/parts/<int:part_id>/preview/",
        PartLabelPreviewView.as_view(),
        name="part-label-preview",
    ),
    path(
        "labels/parts/<int:part_id>/print/", PartLabelPrintView.as_view(), name="part-label-print"
    ),
    path("labels/print/", LabelPrintView.as_view(), name="labels-print"),
    path("labels/print-batch/", LabelPrintBatchView.as_view(), name="labels-print-batch"),
    path("labels/preview/", LabelPreviewView.as_view(), name="labels-preview"),
    path("printer/document/", DocumentPrinterView.as_view(), name="document-printer"),
    path("printer/document/test/", DocumentPrinterTestView.as_view(), name="document-printer-test"),
    path("printer/settings/", PrinterSettingsView.as_view(), name="printer-settings"),
    path("printer/test-label/", PrinterTestLabelView.as_view(), name="printer-test-label"),
    path("printer/gap-detect/", PrinterGapDetectView.as_view(), name="printer-gap-detect"),
    path("printer/self-test/", PrinterSelfTestView.as_view(), name="printer-self-test"),
    path("scan/<str:code>/", ScanView.as_view(), name="scan"),
    path("", include(router.urls)),
]
