from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import SAFE_METHODS
from rest_framework.response import Response

from apps.clients.permissions import CanEditDevice, CanViewDevice
from apps.equipment.board_map_serializers import (
    BoardMarkerSerializer,
    BoardMarkerWriteSerializer,
    BoardPhotoSerializer,
    BoardPhotoWriteSerializer,
)
from apps.equipment.models import BoardImage, BoardRevision
from apps.equipment.services import board_map
from apps.orders.permissions import CanViewOrder
from apps.orders.selectors import orders_visible_to


class BoardMapView(generics.GenericAPIView):
    filter_backends = ()

    def get_permissions(self):
        permissions = [CanViewDevice()]
        if self.request.method not in SAFE_METHODS:
            permissions.append(CanEditDevice())
        return permissions

    def image(self):
        return get_object_or_404(
            BoardImage, board_id=self.kwargs["board_id"], pk=self.kwargs["image_id"]
        )


class BoardPhotosView(BoardMapView):
    serializer_class = BoardPhotoSerializer
    parser_classes = [MultiPartParser]

    def board(self):
        return get_object_or_404(BoardRevision, pk=self.kwargs["board_id"])

    @extend_schema(responses=BoardPhotoSerializer(many=True))
    def get(self, request, board_id):
        return Response(self.get_serializer(self.board().images.all(), many=True).data)

    @extend_schema(request=BoardPhotoWriteSerializer, responses={201: BoardPhotoSerializer})
    def post(self, request, board_id):
        serializer = BoardPhotoWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = board_map.add_image(
            board=self.board(), user=request.user, **serializer.validated_data
        )
        return Response(self.get_serializer(row).data, status=status.HTTP_201_CREATED)


class BoardPhotoView(BoardMapView):
    serializer_class = BoardPhotoSerializer

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request, board_id, image_id):
        image = self.image()
        try:
            stream = board_map.path_for(image.storage_key).open("rb")
        except FileNotFoundError as exc:
            raise Http404("Фото платы не найдено.") from exc
        response = FileResponse(stream, filename=image.filename, content_type=image.mime_type)
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response


class BoardMarkersView(BoardMapView):
    serializer_class = BoardMarkerSerializer

    def serialize(self, rows, *, many):
        objects = rows if many else [rows]
        ids = {row.measurement.revision.entry.order_id for row in objects if row.measurement_id}
        visible = set()
        if ids and CanViewOrder().has_permission(self.request, self):
            visible = set(
                orders_visible_to(user=self.request.user)
                .filter(pk__in=ids)
                .values_list("pk", flat=True)
            )
        return self.get_serializer(rows, many=many, context={"visible_orders": visible}).data

    @extend_schema(responses=BoardMarkerSerializer(many=True))
    def get(self, request, board_id, image_id):
        rows = list(self.image().components.select_related("part", "measurement__revision__entry"))
        return Response(self.serialize(rows, many=True))

    @extend_schema(request=BoardMarkerWriteSerializer, responses={201: BoardMarkerSerializer})
    def post(self, request, board_id, image_id):
        serializer = BoardMarkerWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = board_map.add_marker(
            image=self.image(), user=request.user, **serializer.validated_data
        )
        return Response(self.serialize(row, many=False), status=status.HTTP_201_CREATED)
