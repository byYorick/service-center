from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.warehouse.permissions import CanViewPart
from apps.warehouse.services.recognition import recognize


class MarkingImageSerializer(serializers.Serializer):
    file = serializers.FileField(max_length=180)


class MarkingCandidateSerializer(serializers.Serializer):
    token = serializers.CharField()
    part = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()


class MarkingRecognitionSerializer(serializers.Serializer):
    text = serializers.CharField()
    source = serializers.CharField()
    candidates = MarkingCandidateSerializer(many=True)


class MarkingRecognitionView(APIView):
    permission_classes = [CanViewPart]
    parser_classes = [MultiPartParser]

    @extend_schema(request=MarkingImageSerializer, responses=MarkingRecognitionSerializer)
    def post(self, request):
        serializer = MarkingImageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            MarkingRecognitionSerializer(recognize(serializer.validated_data["file"])).data
        )
