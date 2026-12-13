from django.urls import path
from rest_framework.routers import DefaultRouter

from apps.equipment.board_map_views import BoardMarkersView, BoardPhotosView, BoardPhotoView
from apps.equipment.views import (
    BoardRevisionViewSet,
    EquipmentModelViewSet,
    EquipmentRevisionViewSet,
    FaultCodeViewSet,
)

router = DefaultRouter()
router.register("equipment-models", EquipmentModelViewSet, basename="equipment-model")
router.register("equipment-revisions", EquipmentRevisionViewSet, basename="equipment-revision")
router.register("board-revisions", BoardRevisionViewSet, basename="board-revision")
router.register("fault-codes", FaultCodeViewSet, basename="fault-code")
urlpatterns = [
    path("board-revisions/<int:board_id>/photos/", BoardPhotosView.as_view(), name="board-photos"),
    path(
        "board-revisions/<int:board_id>/photos/<int:image_id>/",
        BoardPhotoView.as_view(),
        name="board-photo",
    ),
    path(
        "board-revisions/<int:board_id>/photos/<int:image_id>/markers/",
        BoardMarkersView.as_view(),
        name="board-markers",
    ),
] + router.urls
