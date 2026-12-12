from rest_framework.routers import DefaultRouter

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
urlpatterns = router.urls
