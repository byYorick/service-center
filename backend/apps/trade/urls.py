from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.trade.views import PurchaseViewSet, SaleViewSet, SupplierViewSet, TeardownViewSet

router = DefaultRouter()
router.register("suppliers", SupplierViewSet, basename="supplier")
router.register("purchases", PurchaseViewSet, basename="purchase")
router.register("sales", SaleViewSet, basename="sale")
router.register("teardowns", TeardownViewSet, basename="teardown")

urlpatterns = [
    path("", include(router.urls)),
]
