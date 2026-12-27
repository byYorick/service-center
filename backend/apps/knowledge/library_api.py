from hashlib import sha256
from io import BytesIO

from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.common.private_files import EXTENSIONS
from apps.equipment.models import EquipmentModel
from apps.knowledge.models import LibraryDocument
from apps.knowledge.services import library
from apps.orders.permissions import CanViewOrder
from apps.quality.permissions import CanManageQuality


class LibrarySerializer(serializers.ModelSerializer):
    class Meta:
        model = LibraryDocument
        fields = (
            "id",
            "title",
            "category",
            "kind",
            "codes",
            "page_hints",
            "filename",
            "size",
            "source",
            "equipment_models",
        )
        read_only_fields = fields


class LibraryQuery(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, max_length=150)
    model = serializers.PrimaryKeyRelatedField(
        queryset=EquipmentModel.objects.all(), required=False
    )
    kind = serializers.CharField(required=False, max_length=120, allow_blank=True)
    local = serializers.BooleanField(default=False)


class LibraryList(generics.ListAPIView):
    permission_classes = [CanViewOrder]
    serializer_class = LibrarySerializer
    filter_backends = ()

    @extend_schema(parameters=[LibraryQuery], tags=["knowledge"])
    def get(self, request):
        return super().get(request)

    def get_queryset(self):
        params = LibraryQuery(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        filters = params.validated_data
        qs = LibraryDocument.objects.prefetch_related("equipment_models")
        if filters.get("model"):
            model = filters["model"]
            match = Q(equipment_models=model)
            term = library.normalize(model.name)
            if len(term) >= 4:
                match |= Q(search_text__contains=term)
            qs = qs.filter(match).distinct()
        if filters.get("kind"):
            qs = qs.filter(kind=filters["kind"])
        if filters["local"]:
            qs = qs.filter(storage_key__isnull=False)
        for word in filters.get("q", "").split()[:12]:
            qs = qs.filter(search_text__contains=library.normalize(word))
        return qs


class LibraryUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    model = serializers.PrimaryKeyRelatedField(
        queryset=EquipmentModel.objects.all(), required=False
    )
    kind = serializers.CharField(required=False, max_length=120)
    source = serializers.URLField(required=False, max_length=1500)
    rights_confirmed = serializers.BooleanField()

    def validate(self, attrs):
        if not attrs.pop("rights_confirmed"):
            raise serializers.ValidationError("Подтвердите право хранить документы.")
        if attrs["file"].size > 20 * library.MIB:
            raise serializers.ValidationError("Свыше 20 МиБ используйте серверный импорт.")
        return attrs


class LibraryResultSerializer(serializers.Serializer):
    created = serializers.IntegerField()
    restored = serializers.IntegerField()
    duplicates = serializers.IntegerField()
    skipped = serializers.IntegerField()


class LibraryUpload(generics.GenericAPIView):
    permission_classes = [CanManageQuality]
    serializer_class = LibraryUploadSerializer
    parser_classes = [MultiPartParser]

    @extend_schema(responses=LibraryResultSerializer, tags=["knowledge"])
    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(library.import_documents(user=request.user, **serializer.validated_data))


class LibraryDownload(generics.GenericAPIView):
    permission_classes = [CanViewOrder]
    serializer_class = LibrarySerializer
    queryset = LibraryDocument.objects.filter(storage_key__isnull=False)

    @extend_schema(responses=OpenApiTypes.BINARY, tags=["knowledge"])
    def get(self, request, pk):
        row = get_object_or_404(self.get_queryset(), pk=pk)
        try:
            with library.path_for(row.storage_key).open("rb") as stream:
                raw = stream.read(row.size + 1)
        except FileNotFoundError as exc:
            raise Http404 from exc
        if len(raw) != row.size or sha256(raw).hexdigest() != row.digest:
            raise Http404("Файл повреждён.")
        ext = "." + row.filename.rsplit(".", 1)[-1].lower()
        response = FileResponse(
            BytesIO(raw),
            as_attachment=True,
            filename=row.filename,
            content_type=EXTENSIONS.get(ext, "text/plain"),
        )
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response
