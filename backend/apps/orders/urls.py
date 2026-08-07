from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.orders.views import RepairOrderViewSet, WorkTypeViewSet

router = DefaultRouter()
router.register("work-types", WorkTypeViewSet, basename="work-type")
router.register("orders", RepairOrderViewSet, basename="order")

urlpatterns = [
    path("", include(router.urls)),
]
