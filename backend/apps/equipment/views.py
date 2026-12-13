import django_filters
from django.db.models import Q
from rest_framework import mixins, viewsets
from rest_framework.permissions import SAFE_METHODS

from apps.clients.permissions import CanEditDevice, CanViewDevice
from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode
from apps.equipment.serializers import (
    BoardRevisionSerializer,
    EquipmentModelSerializer,
    EquipmentRevisionSerializer,
    FaultCodeSerializer,
)
from apps.equipment.services import catalog


class CatalogViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_permissions(self):
        if self.request.method in SAFE_METHODS:
            return [CanViewDevice()]
        return [CanViewDevice(), CanEditDevice()]

    def perform_create(self, serializer):
        serializer.instance = catalog.save_record(
            model=self.queryset.model,
            fields=serializer.validated_data,
        )

    def perform_update(self, serializer):
        serializer.instance = catalog.save_record(
            model=self.queryset.model,
            fields=serializer.validated_data,
            pk=serializer.instance.pk,
        )


class EquipmentModelViewSet(CatalogViewSet):
    queryset = EquipmentModel.objects.all()
    serializer_class = EquipmentModelSerializer
    search_fields = ("manufacturer", "name", "kind")


class EquipmentRevisionViewSet(CatalogViewSet):
    queryset = EquipmentRevision.objects.select_related("equipment_model")
    serializer_class = EquipmentRevisionSerializer
    filterset_fields = ("equipment_model",)
    search_fields = ("code", "hardware_revision", "firmware_revision")


class BoardRevisionViewSet(CatalogViewSet):
    queryset = BoardRevision.objects.select_related("equipment_revision__equipment_model")
    serializer_class = BoardRevisionSerializer
    filterset_fields = ("equipment_revision",)
    search_fields = ("pcb_code", "version", "functional_block")


class FaultCodeFilter(django_filters.FilterSet):
    applies_to = django_filters.NumberFilter(method="filter_applicable")

    def filter_applicable(self, queryset, name, value):
        return queryset.filter(Q(equipment_revision_id=value) | Q(equipment_revision__isnull=True))

    class Meta:
        model = FaultCode
        fields = ("equipment_model", "equipment_revision")


class FaultCodeViewSet(CatalogViewSet):
    queryset = FaultCode.objects.select_related("equipment_model", "equipment_revision")
    serializer_class = FaultCodeSerializer
    filterset_class = FaultCodeFilter
    search_fields = ("code", "description")
