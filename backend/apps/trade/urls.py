from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.trade.basket_views import BasketCompareView
from apps.trade.feed_views import OfferFeedPreviewView
from apps.trade.supply_views import (
    DeficitView,
    ProcurementNeedsView,
    PurchaseRequestViewSet,
    SupplierOfferViewSet,
)
from apps.trade.views import PurchaseViewSet, SaleViewSet, SupplierViewSet, TeardownViewSet

router = DefaultRouter()
router.register("supplier-offers", SupplierOfferViewSet, basename="supplier-offer")
router.register("purchase-requests", PurchaseRequestViewSet, basename="purchase-request")
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("purchases", PurchaseViewSet, basename="purchase")
router.register("sales", SaleViewSet, basename="sale")
router.register("teardowns", TeardownViewSet, basename="teardown")

urlpatterns = [
    path("supplier-offers/compare-baskets/", BasketCompareView.as_view(), name="compare-baskets"),
    path(
        "supplier-offer-feeds/preview/",
        OfferFeedPreviewView.as_view(),
        name="supplier-feed-preview",
    ),
    path("procurement/deficit/", DeficitView.as_view(), name="procurement-deficit"),
    path("procurement/needs/", ProcurementNeedsView.as_view(), name="procurement-needs"),
    path("", include(router.urls)),
]
