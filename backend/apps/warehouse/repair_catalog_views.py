from django.db.models import Q
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.filters import SearchFilter
from rest_framework.response import Response

from apps.accounts.roles import ROLE_ADMIN
from apps.accounts.services.permissions import user_role
from apps.common.idempotency import replayable
from apps.warehouse.models import PartAlternative, RepairKit
from apps.warehouse.permissions import CanViewPart
from apps.warehouse.repair_catalog_selectors import kit_availability
from apps.warehouse.repair_catalog_serializers import (
    AlternativeReviewSerializer,
    AlternativeSerializer,
    AlternativeWriteSerializer,
    KitAvailabilitySerializer,
    KitSerializer,
    KitWriteSerializer,
)
from apps.warehouse.services import repair_catalog


class CanManageRepairCatalog(CanViewPart):
    message = "Изменять аналоги и комплекты может администратор."

    def has_permission(self, request, view):
        return super().has_permission(request, view) and (
            request.user.is_superuser or user_role(request.user) == ROLE_ADMIN
        )


class RepairCatalogView(generics.GenericAPIView):
    def get_permissions(self):
        return (
            [CanViewPart()]
            if self.request.method in ("GET", "HEAD", "OPTIONS")
            else [CanManageRepairCatalog()]
        )


class AlternativeListView(generics.ListAPIView, RepairCatalogView):
    serializer_class = AlternativeSerializer
    queryset = PartAlternative.objects.filter(
        part__is_active=True, replacement__is_active=True
    ).select_related("replacement", "board")
    filter_backends = (DjangoFilterBackend,)
    filterset_fields = ("part", "replacement", "status")

    def get_queryset(self):
        qs = super().get_queryset()
        board = self.request.query_params.get("board", "")
        if board.isdecimal() and len(board) <= 10:
            return qs.filter(Q(board_id=int(board)) | Q(board__isnull=True))
        return qs

    @extend_schema(request=AlternativeWriteSerializer, responses={201: AlternativeSerializer})
    def post(self, request):
        serializer = AlternativeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = repair_catalog.create_alternative(user=request.user, data=serializer.validated_data)
        return Response(AlternativeSerializer(row).data, status=status.HTTP_201_CREATED)


class AlternativeReviewView(RepairCatalogView):
    serializer_class = AlternativeSerializer
    queryset = PartAlternative.objects.select_related("replacement", "board")

    @extend_schema(request=AlternativeReviewSerializer)
    def put(self, request, pk):
        serializer = AlternativeReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = repair_catalog.review_alternative(
            alternative=self.get_object(), user=request.user, data=serializer.validated_data
        )
        return Response(AlternativeSerializer(row).data)


class KitListView(generics.ListAPIView, RepairCatalogView):
    serializer_class = KitSerializer
    queryset = RepairKit.objects.select_related("board").prefetch_related("items__part")
    filter_backends = (SearchFilter,)
    search_fields = ("code", "name")

    @extend_schema(request=KitWriteSerializer, responses={201: KitSerializer})
    @replayable()
    def post(self, request):
        serializer = KitWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        kit = repair_catalog.publish_kit(user=request.user, **serializer.validated_data)
        return Response(KitSerializer(kit).data, status=status.HTTP_201_CREATED)


class KitAvailabilityView(RepairCatalogView):
    serializer_class = KitAvailabilitySerializer
    queryset = RepairKit.objects.all()

    @extend_schema(responses=KitAvailabilitySerializer(many=True))
    def get(self, request, pk):
        return Response(
            KitAvailabilitySerializer(kit_availability(self.get_object()), many=True).data
        )
