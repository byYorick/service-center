from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.filters import SearchFilter

from apps.common.idempotency import replayable
from apps.diagnostics.views import OrderTechnicalView
from apps.knowledge.models import RepairCase
from apps.knowledge.serializers import RepairCaseSerializer, RepairCaseWriteSerializer
from apps.knowledge.services import cases
from apps.orders.permissions import CanViewOrder
from apps.quality.permissions import CanManageQuality


class RepairCaseListView(generics.ListAPIView):
    serializer_class = RepairCaseSerializer
    permission_classes = [CanViewOrder]
    queryset = RepairCase.objects.select_related(
        "equipment_model", "equipment_revision", "fault_code", "part"
    )
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ("equipment_model", "equipment_revision", "fault_code", "part")
    search_fields = (
        "symptom",
        "cause",
        "action",
        "outcome",
        "equipment_model__name",
        "equipment_revision__code",
        "fault_code__code",
        "part__article",
    )


class RepairCasePublishView(OrderTechnicalView):
    serializer_class = RepairCaseSerializer
    write_permission = CanManageQuality

    @extend_schema(
        request=RepairCaseWriteSerializer, responses={201: RepairCaseSerializer}, tags=["knowledge"]
    )
    @replayable(access="get_order")
    def post(self, request, order_id):
        return self.created(
            cases.publish_case(
                order=self.get_order(),
                user=request.user,
                content=self.validated(RepairCaseWriteSerializer),
            )
        )
