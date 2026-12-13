from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.orders.requirement_views import (
    KitApplyView,
    QuickConsumeView,
    RequirementCancelView,
    RequirementListView,
    RequirementReserveView,
    StockReservationActionView,
)
from apps.orders.views import RepairOrderViewSet, WorkTypeViewSet

router = DefaultRouter()
router.register("work-types", WorkTypeViewSet, basename="work-type")
router.register("orders", RepairOrderViewSet, basename="order")

urlpatterns = [
    path(
        "orders/<int:order_id>/repair-kits/", KitApplyView.as_view(), name="order-apply-repair-kit"
    ),
    path(
        "orders/<int:order_id>/part-requirements/",
        RequirementListView.as_view(),
        name="order-requirements",
    ),
    path(
        "orders/<int:order_id>/part-requirements/<int:requirement_id>/reserve/",
        RequirementReserveView.as_view(),
        name="order-requirement-reserve",
    ),
    path(
        "orders/<int:order_id>/part-requirements/<int:requirement_id>/cancel/",
        RequirementCancelView.as_view(),
        name="order-requirement-cancel",
    ),
    path(
        "orders/<int:order_id>/part-requirements/<int:requirement_id>/reserve-and-use/",
        QuickConsumeView.as_view(),
        name="order-requirement-quick",
    ),
    path(
        "orders/<int:order_id>/part-requirements/<int:requirement_id>/"
        "reservations/<int:reservation_id>/<str:operation>/",
        StockReservationActionView.as_view(),
        name="order-reservation-action",
    ),
    path("", include(router.urls)),
]
