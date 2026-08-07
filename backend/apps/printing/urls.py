from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.printing.views import (
    LabelPreviewView,
    LabelPrintBatchView,
    LabelPrintView,
    PrinterGapDetectView,
    PrinterSelfTestView,
    PrintJobViewSet,
    ScanView,
)

router = DefaultRouter()
router.register("print-jobs", PrintJobViewSet, basename="print-job")

urlpatterns = [
    path("labels/print/", LabelPrintView.as_view(), name="labels-print"),
    path("labels/print-batch/", LabelPrintBatchView.as_view(), name="labels-print-batch"),
    path("labels/preview/", LabelPreviewView.as_view(), name="labels-preview"),
    path("printer/gap-detect/", PrinterGapDetectView.as_view(), name="printer-gap-detect"),
    path("printer/self-test/", PrinterSelfTestView.as_view(), name="printer-self-test"),
    path("scan/<str:code>/", ScanView.as_view(), name="scan"),
    path("", include(router.urls)),
]
