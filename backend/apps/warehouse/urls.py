from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.warehouse.client_stock_views import (
    ClientConsignmentReportView,
    ClientReceiptViewSet,
    ClientStockViewSet,
)
from apps.warehouse.component_views import (
    ComponentAttachmentDownloadView,
    ComponentAttachmentUploadView,
    ComponentImportTemplateView,
    ComponentImportView,
    ComponentUnitsView,
    ManufacturerViewSet,
    ParameterDefinitionViewSet,
    PartComponentView,
)
from apps.warehouse.location_views import (
    LotLocationsView,
    QuarantineReleaseView,
    StorageLocationViewSet,
)
from apps.warehouse.recognition_views import MarkingRecognitionView
from apps.warehouse.repair_catalog_views import (
    AlternativeListView,
    AlternativeReviewView,
    KitAvailabilityView,
    KitListView,
)
from apps.warehouse.views import (
    InventoryViewSet,
    LotViewSet,
    PartCategoryViewSet,
    PartViewSet,
    StockViewSet,
)

router = DefaultRouter()
router.register("manufacturers", ManufacturerViewSet, basename="manufacturer")
router.register(
    "part-parameter-definitions", ParameterDefinitionViewSet, basename="part-parameter-definition"
)
router.register("part-categories", PartCategoryViewSet, basename="part-category")
router.register("parts", PartViewSet, basename="part")
router.register("lots", LotViewSet, basename="lot")
router.register("storage-locations", StorageLocationViewSet, basename="storage-location")
router.register("stock", StockViewSet, basename="stock")
router.register("inventories", InventoryViewSet, basename="inventory")
router.register("client-receipts", ClientReceiptViewSet, basename="client-receipt")

client_stock_list = ClientStockViewSet.as_view({"get": "list"})
client_stock_movements = ClientStockViewSet.as_view({"get": "movements"})
client_stock_take = ClientStockViewSet.as_view({"post": "take_for_repair"})
client_stock_return = ClientStockViewSet.as_view({"post": "return_to_client"})
client_stock_receive_removed = ClientStockViewSet.as_view({"post": "receive_removed"})

urlpatterns = [
    path("marking-recognition/", MarkingRecognitionView.as_view(), name="marking-recognition"),
    path("part-alternatives/", AlternativeListView.as_view(), name="part-alternatives"),
    path(
        "part-alternatives/<int:pk>/",
        AlternativeReviewView.as_view(),
        name="part-alternative-review",
    ),
    path("repair-kits/", KitListView.as_view(), name="repair-kits"),
    path(
        "repair-kits/<int:pk>/availability/",
        KitAvailabilityView.as_view(),
        name="repair-kit-availability",
    ),
    path("lots/<int:lot_id>/locations/", LotLocationsView.as_view(), name="lot-locations"),
    path("stock/quarantine-releases/", QuarantineReleaseView.as_view(), name="quarantine-release"),
    path("parts/<int:part_id>/component/", PartComponentView.as_view(), name="part-component"),
    path(
        "parts/<int:part_id>/attachments/",
        ComponentAttachmentUploadView.as_view(),
        name="part-attachment-upload",
    ),
    path(
        "parts/<int:part_id>/attachments/<int:attachment_id>/download/",
        ComponentAttachmentDownloadView.as_view(),
        name="part-attachment-download",
    ),
    path("part-parameter-units/", ComponentUnitsView.as_view(), name="part-parameter-units"),
    path("part-imports/", ComponentImportView.as_view(), name="part-import"),
    path(
        "part-imports/template/", ComponentImportTemplateView.as_view(), name="part-import-template"
    ),
    path(
        "clients/<int:client_pk>/stock/",
        client_stock_list,
        name="client-stock-list",
    ),
    path(
        "clients/<int:client_pk>/stock/movements/",
        client_stock_movements,
        name="client-stock-movements",
    ),
    path(
        "clients/<int:client_pk>/stock/take-for-repair/",
        client_stock_take,
        name="client-stock-take-for-repair",
    ),
    path(
        "clients/<int:client_pk>/stock/return/",
        client_stock_return,
        name="client-stock-return",
    ),
    path(
        "clients/<int:client_pk>/stock/receive-removed/",
        client_stock_receive_removed,
        name="client-stock-receive-removed",
    ),
    path(
        "reports/client-consignment/",
        ClientConsignmentReportView.as_view(),
        name="report-client-consignment",
    ),
    path("", include(router.urls)),
]
