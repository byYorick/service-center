from drf_spectacular.utils import extend_schema
from rest_framework import generics, status
from rest_framework.response import Response

from apps.common.idempotency import replayable
from apps.diagnostics.permissions import CanWriteJournal
from apps.diagnostics.views import OrderTechnicalView
from apps.quality import selectors
from apps.quality.permissions import CanReadOrManageTemplates
from apps.quality.serializers import (
    ProtocolWriteSerializer,
    QualityProtocolSerializer,
    QualityTemplateSerializer,
    TemplateWriteSerializer,
)
from apps.quality.services import protocols


class TemplateView(generics.ListAPIView):
    serializer_class = QualityTemplateSerializer
    permission_classes = [CanReadOrManageTemplates]

    def get_queryset(self):
        return selectors.current_templates()

    @extend_schema(
        request=TemplateWriteSerializer,
        responses={201: QualityTemplateSerializer},
        tags=["quality"],
    )
    @replayable()
    def post(self, request):
        serializer = TemplateWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        template = protocols.publish_template(user=request.user, **serializer.validated_data)
        return Response(self.get_serializer(template).data, status=status.HTTP_201_CREATED)


class ProtocolView(OrderTechnicalView):
    serializer_class = QualityProtocolSerializer
    write_permission = CanWriteJournal

    @extend_schema(responses=QualityProtocolSerializer(many=True), tags=["quality"])
    def get(self, request, order_id):
        return self.list_rows(selectors.protocols_for(self.get_order()))

    @extend_schema(
        request=ProtocolWriteSerializer,
        responses={201: QualityProtocolSerializer},
        tags=["quality"],
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        return self.created(
            protocols.record_protocol(
                order=self.get_order(),
                user=request.user,
                **self.validated(ProtocolWriteSerializer),
            )
        )
