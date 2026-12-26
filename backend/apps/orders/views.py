from __future__ import annotations

import django_filters
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import (
    OpenApiParameter,
    PolymorphicProxySerializer,
    extend_schema,
    extend_schema_view,
)
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.request import Request
from rest_framework.response import Response

from apps.accounts import selectors as account_selectors
from apps.accounts.models import User
from apps.clients.models import Client, Device, Warehouse
from apps.common.catalog import apply_catalog_active_filter, hard_or_soft_delete
from apps.common.idempotency import replayable
from apps.finance.models import Payment
from apps.finance.serializers import (
    PaymentActionResponseSerializer,
    PaymentCreateSerializer,
    PaymentSerializer,
    RefundSerializer,
    payment_action_payload,
)
from apps.finance.services import payments as payments_service
from apps.loaners.models import LoanerItem
from apps.loaners.permissions import CanIssueLoaner
from apps.loaners.serializers import (
    LoanerIssueCreateSerializer,
    LoanerIssueSerializer,
    order_money_block,
    serialize_loaner_issue,
)
from apps.loaners.services import issues as issues_service
from apps.orders import selectors
from apps.orders.models import OrderPart, OrderStatus, OrderWork, RepairOrder, WorkType
from apps.orders.permissions import (
    CanAddWorkType,
    CanAssignTechnician,
    CanCreateOrder,
    CanDeactivateWorkType,
    CanEditWorkType,
    CanPayOrder,
    CanUpdateOrder,
    CanViewOrder,
    CanViewWorkType,
    CanWriteOrderParts,
    CanWriteOrderWorks,
)
from apps.orders.serializers import (
    AssignTechnicianSerializer,
    BoardResponseSerializer,
    BulkTransitionResponseSerializer,
    BulkTransitionSerializer,
    DeviceLocationOptionSerializer,
    FollowSerializer,
    OpenWarrantyReturnSerializer,
    OrderEquipmentWriteSerializer,
    OrderPartAlternativeSerializer,
    OrderPartBulkWriteSerializer,
    OrderPartSerializer,
    OrderPartWriteSerializer,
    OrderWorkBulkWriteSerializer,
    OrderWorkSerializer,
    OrderWorkWriteSerializer,
    RemovedSerializer,
    RepairOrderBulkCreateSerializer,
    RepairOrderBulkResultSerializer,
    RepairOrderCreateSerializer,
    RepairOrderDetailSerializer,
    RepairOrderListSerializer,
    RepairOrderUpdateSerializer,
    ReviewSerializer,
    StatusChangeSerializer,
    TechnicianOptionSerializer,
    TransitionResponseSerializer,
    TransitionSerializer,
    WorkTypeSerializer,
    WorkTypeUpdateSerializer,
    WorkTypeWriteSerializer,
)
from apps.orders.services import equipment as equipment_service
from apps.orders.services import orders as orders_service
from apps.orders.services import parts as parts_service
from apps.orders.services import review
from apps.orders.services import work_types as work_types_service
from apps.orders.services import works as works_service
from apps.warehouse.models import Part, StockLot


class WorkTypeFilter(django_filters.FilterSet):
    category = django_filters.CharFilter()
    is_active = django_filters.BooleanFilter()

    class Meta:
        model = WorkType
        fields = ("category", "is_active")


@extend_schema_view(
    list=extend_schema(responses={200: WorkTypeSerializer}, tags=["work-types"]),
    retrieve=extend_schema(responses={200: WorkTypeSerializer}, tags=["work-types"]),
    create=extend_schema(
        request=WorkTypeWriteSerializer,
        responses={201: WorkTypeSerializer},
        tags=["work-types"],
    ),
    partial_update=extend_schema(
        request=WorkTypeUpdateSerializer,
        responses={200: WorkTypeSerializer},
        tags=["work-types"],
    ),
    destroy=extend_schema(responses={204: None}, tags=["work-types"]),
)
class WorkTypeViewSet(viewsets.ModelViewSet):
    queryset = WorkType.objects.all()
    serializer_class = WorkTypeSerializer
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_class = WorkTypeFilter
    search_fields = ("name", "category")
    ordering_fields = ("name", "category", "price", "created_at")
    ordering = ("category", "name")

    def get_permissions(self):
        if self.action == "create":
            return [CanAddWorkType()]
        if self.action in ("partial_update", "update"):
            return [CanEditWorkType()]
        if self.action == "destroy":
            return [CanDeactivateWorkType()]
        return [CanViewWorkType()]

    def filter_queryset(self, queryset):
        qs = super().filter_queryset(queryset)
        return apply_catalog_active_filter(qs, self.request)

    @replayable()
    def create(self, request: Request, *args, **kwargs) -> Response:
        serializer = WorkTypeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        work_type = work_types_service.create_work_type(**serializer.validated_data)
        return Response(WorkTypeSerializer(work_type).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        work_type = self.get_object()
        serializer = WorkTypeUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = work_types_service.update_work_type(
            work_type=work_type,
            **serializer.validated_data,
        )
        return Response(WorkTypeSerializer(updated).data)

    def destroy(self, request: Request, *args, **kwargs) -> Response:
        work_type = self.get_object()
        hard_or_soft_delete(
            instance=work_type,
            request=request,
            deactivate=lambda obj: work_types_service.deactivate_work_type(work_type=obj),
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class RepairOrderFilter(django_filters.FilterSet):
    focus = django_filters.ChoiceFilter(
        choices=[(v, v) for v in ("today", "call", "waiting", "supply", "stage")],
        method="attention",
    )

    def attention(self, queryset, name, value):
        return review.focus(queryset, value)

    status = django_filters.CharFilter()
    status_group = django_filters.CharFilter(method="filter_status_group")
    urgency = django_filters.CharFilter()
    issued_with_debt = django_filters.BooleanFilter()
    technician = django_filters.NumberFilter(field_name="technician_id")
    client = django_filters.NumberFilter(field_name="client_id")
    device = django_filters.NumberFilter(field_name="device_id")
    equipment_model = django_filters.NumberFilter(field_name="equipment_model_id")
    equipment_revision = django_filters.NumberFilter(field_name="equipment_revision_id")
    board_revision = django_filters.NumberFilter(field_name="board_revision_id")
    fault_code = django_filters.NumberFilter(field_name="fault_code_id")
    diagnostic_part = django_filters.NumberFilter(
        field_name="diagnostic_entries__revisions__part_id",
        distinct=True,
    )
    overdue = django_filters.BooleanFilter(method="filter_overdue")
    issued_from = django_filters.DateFilter(field_name="closed_at", lookup_expr="date__gte")
    issued_to = django_filters.DateFilter(field_name="closed_at", lookup_expr="date__lte")
    accepted_from = django_filters.IsoDateTimeFilter(field_name="accepted_at", lookup_expr="gte")
    accepted_to = django_filters.IsoDateTimeFilter(field_name="accepted_at", lookup_expr="lte")

    class Meta:
        model = RepairOrder
        fields = (
            "status",
            "status_group",
            "urgency",
            "issued_with_debt",
            "technician",
            "client",
            "device",
            "equipment_model",
            "equipment_revision",
            "board_revision",
            "fault_code",
            "diagnostic_part",
            "overdue",
            "issued_from",
            "issued_to",
            "accepted_from",
            "accepted_to",
        )

    def filter_status_group(self, queryset, name, value):  # noqa: ANN001
        # open — как плитка dashboard «Заказов в работе».
        if value == "open":
            return queryset.exclude(status__in=selectors.IN_PROGRESS_EXCLUDED_STATUSES)
        return queryset

    def filter_overdue(self, queryset, name, value):  # noqa: ANN001
        now = timezone.now()
        overdue_q = queryset.filter(promised_at__lt=now).exclude(status=OrderStatus.ISSUED)
        if value:
            return overdue_q
        return queryset.exclude(pk__in=overdue_q.values("pk"))


def _detail_response(order: RepairOrder, request: Request) -> Response:
    order = selectors.orders_detail_queryset(user=request.user).get(pk=order.pk)
    return Response(RepairOrderDetailSerializer(order, context={"request": request}).data)


def _order_money_payload(*, order: RepairOrder) -> dict[str, str]:
    totals = selectors.order_totals(order=order)
    money = selectors.order_money(order=order, totals=totals)
    return {
        "works_total": f"{totals.works_total:.2f}",
        "parts_total": f"{totals.parts_total:.2f}",
        "total": f"{totals.total:.2f}",
        "paid": f"{money.paid:.2f}",
        "debt": f"{money.debt:.2f}",
    }


def _resolve_work_item(data: dict) -> dict:
    work_type = get_object_or_404(WorkType, pk=data["work_type"])
    performer = None
    if data.get("performer") is not None:
        performer = get_object_or_404(User, pk=data["performer"])
    return {
        "work_type": work_type,
        "quantity": data.get("quantity", "1"),
        "price": data.get("price"),
        "discount": data.get("discount"),
        "performer": performer,
        "duration_minutes": data.get("duration_minutes"),
    }


def _resolve_part_item(data: dict) -> dict:
    lot = get_object_or_404(StockLot, pk=data["lot"]) if data.get("lot") is not None else None
    part = get_object_or_404(Part, pk=data["part"]) if data.get("part") is not None else None
    warehouse = (
        get_object_or_404(Warehouse, pk=data["warehouse"])
        if data.get("warehouse") is not None
        else None
    )
    return {
        "quantity": data["quantity"],
        "lot": lot,
        "part": part,
        "warehouse": warehouse,
        "price": data.get("price"),
    }


class QueueOrdering(OrderingFilter):
    def filter_queryset(self, request, queryset, view):
        params = request.query_params
        if not params.get("ordering"):
            if (
                params.get("status_group") == "open"
                or params.get("focus") in ("today", "call")
                or params.get("overdue") == "true"
            ):
                return selectors.priority_queue(queryset)
            if view.action == "board":
                return queryset.order_by("promised_at", "id")
        return super().filter_queryset(request, queryset, view)


class OrderSearchFilter(SearchFilter):
    def filter_queryset(self, request, queryset, view):
        terms = self.get_search_terms(request)
        if len(terms) == 1:
            return selectors.match_order_term(
                queryset, term=terms[0], fields=self.get_search_fields(view, request)
            )
        return super().filter_queryset(request, queryset, view)


@extend_schema_view(
    list=extend_schema(responses={200: RepairOrderListSerializer}, tags=["orders"]),
    retrieve=extend_schema(responses={200: RepairOrderDetailSerializer}, tags=["orders"]),
    create=extend_schema(
        request=PolymorphicProxySerializer(
            component_name="OrderIntake",
            serializers=[RepairOrderCreateSerializer, RepairOrderBulkCreateSerializer],
            resource_type_field_name=None,
        ),
        responses={
            201: PolymorphicProxySerializer(
                component_name="OrderIntakeResult",
                serializers=[RepairOrderDetailSerializer, RepairOrderBulkResultSerializer],
                resource_type_field_name=None,
            )
        },
        tags=["orders"],
    ),
    partial_update=extend_schema(
        request=RepairOrderUpdateSerializer,
        responses={200: RepairOrderDetailSerializer},
        tags=["orders"],
    ),
)
class RepairOrderViewSet(viewsets.ModelViewSet):
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filter_backends = (DjangoFilterBackend, OrderSearchFilter, QueueOrdering)
    filterset_class = RepairOrderFilter
    search_fields = (
        "number",
        "client__name",
        "client__phone",
        "device__serial_number",
        "equipment_model__manufacturer",
        "equipment_model__name",
        "equipment_revision__code",
        "board_revision__pcb_code",
        "fault_code__code",
        "defect_declared",
        "diagnosis",
        "diagnostic_entries__revisions__text",
        "diagnostic_entries__revisions__part__article",
        "barcode",
    )
    ordering_fields = ("accepted_at", "promised_at", "number", "status")
    ordering = ("-accepted_at", "-id")

    def get_permissions(self):
        if self.action == "create":
            return [CanCreateOrder()]
        if self.action == "removed":
            return [CanViewOrder(), CanWriteOrderParts()]
        if self.action == "follow":
            return [CanViewOrder(), CanUpdateOrder()]
        if self.action == "open_warranty_return":
            return [CanCreateOrder()]
        if self.action in (
            "partial_update",
            "update",
            "transition",
            "bulk_transition",
            "equipment",
        ):
            return [CanUpdateOrder()]
        if self.action == "assign_technician":
            return [CanAssignTechnician()]
        if self.action == "technicians":
            # Список для назначения и фильтра: не полный CRUD сотрудников.
            return [CanViewOrder()]
        if self.action == "payments":
            if self.request.method in ("GET", "HEAD", "OPTIONS"):
                return [CanViewOrder()]
            return [CanPayOrder()]
        if self.action == "refund":
            return [CanPayOrder()]
        if self.action in ("works", "destroy_work"):
            if self.request.method in ("GET", "HEAD", "OPTIONS"):
                return [CanViewOrder()]
            return [CanWriteOrderWorks()]
        if self.action in ("parts", "destroy_part", "part_alternative"):
            if self.request.method in ("GET", "HEAD", "OPTIONS"):
                return [CanViewOrder()]
            return [CanWriteOrderParts()]
        if self.action == "loaners":
            if self.request.method in ("GET", "HEAD", "OPTIONS"):
                return [CanViewOrder()]
            return [CanIssueLoaner()]
        return [CanViewOrder()]

    def get_queryset(self):
        qs = selectors.orders_visible_to(user=self.request.user)
        if self.action == "list":
            return selectors.orders_for_list(qs)
        if self.action in ("retrieve", "partial_update", "create"):
            return selectors.orders_detail_queryset(user=self.request.user)
        return qs

    def get_serializer_class(self):
        if self.action == "list":
            return RepairOrderListSerializer
        return RepairOrderDetailSerializer

    @replayable()
    def create(self, request: Request, *args, **kwargs) -> Response:
        if isinstance(request.data, dict) and "items" in request.data:
            serializer = RepairOrderBulkCreateSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            data = serializer.validated_data
            client = get_object_or_404(Client, pk=data["client"])
            technician = None
            if data.get("technician") is not None:
                technician = get_object_or_404(User, pk=data["technician"])
            resolved = [
                {**row, "device": get_object_or_404(Device, pk=row["device"])}
                for row in data["items"]
            ]
            created = orders_service.create_many(
                client=client,
                items=resolved,
                receptionist=request.user,
                urgency=data.get("urgency", "normal"),
                promised_at=data.get("promised_at"),
                estimate=data.get("estimate"),
                discount=data.get("discount"),
                warranty_days=data.get("warranty_days"),
                diagnosis=data.get("diagnosis", ""),
                technician=technician,
            )
            detail_qs = selectors.orders_detail_queryset(user=request.user)
            by_id = {row.pk: row for row in detail_qs.filter(pk__in=[o.pk for o in created])}
            ordered = [by_id[o.pk] for o in created]
            return Response(
                {
                    "items": RepairOrderDetailSerializer(
                        ordered,
                        many=True,
                        context={"request": request},
                    ).data,
                },
                status=status.HTTP_201_CREATED,
            )

        serializer = RepairOrderCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        client = get_object_or_404(Client, pk=data["client"])
        device = get_object_or_404(Device, pk=data["device"])
        technician = None
        if data.get("technician") is not None:
            technician = get_object_or_404(User, pk=data["technician"])
        order = orders_service.create(
            client=client,
            device=device,
            defect_declared=data.get("defect_declared", ""),
            receptionist=request.user,
            completeness=data.get("completeness", ""),
            appearance=data.get("appearance", ""),
            urgency=data.get("urgency", "normal"),
            promised_at=data.get("promised_at"),
            estimate=data.get("estimate"),
            discount=data.get("discount"),
            warranty_days=data.get("warranty_days"),
            diagnosis=data.get("diagnosis", ""),
            technician=technician,
            device_location=data.get("device_location"),
        )
        return Response(
            RepairOrderDetailSerializer(
                selectors.orders_detail_queryset(user=request.user).get(pk=order.pk),
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    def partial_update(self, request: Request, *args, **kwargs) -> Response:
        order = self.get_object()
        serializer = RepairOrderUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = orders_service.update(order=order, user=request.user, **serializer.validated_data)
        return _detail_response(updated, request)

    @extend_schema(
        request=OrderEquipmentWriteSerializer,
        responses=RepairOrderDetailSerializer,
        tags=["orders"],
    )
    @action(detail=True, methods=["patch"])
    def equipment(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        serializer = OrderEquipmentWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = equipment_service.update_equipment(
            order=order,
            user=request.user,
            fields=serializer.validated_data,
        )
        return _detail_response(updated, request)

    @extend_schema(
        parameters=[OpenApiParameter("search", str), OpenApiParameter("page_size", int)],
        responses=DeviceLocationOptionSerializer(many=True),
        tags=["orders"],
    )
    @action(detail=False, methods=["get"], url_path="device-locations")
    def device_locations(self, request: Request) -> Response:
        rows = selectors.intake_locations(search=request.query_params.get("search", "").strip())
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(DeviceLocationOptionSerializer(page, many=True).data)

    @extend_schema(
        request=AssignTechnicianSerializer,
        responses={200: RepairOrderDetailSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["post"], url_path="assign-technician")
    def assign_technician(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        serializer = AssignTechnicianSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        technician = get_object_or_404(User, pk=serializer.validated_data["technician"])
        updated = orders_service.assign_technician(
            order=order,
            user=request.user,
            technician=technician,
        )
        return _detail_response(updated, request)

    @extend_schema(
        request=OpenWarrantyReturnSerializer,
        responses={201: RepairOrderDetailSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["post"], url_path="open-warranty-return")
    @replayable(access="get_object")
    def open_warranty_return(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        serializer = OpenWarrantyReturnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        technician = None
        if data.get("technician") is not None:
            technician = get_object_or_404(User, pk=data["technician"])
        new_order = orders_service.open_warranty_return(
            order=order,
            user=request.user,
            defect_declared=data.get("defect_declared", ""),
            completeness=data.get("completeness", ""),
            appearance=data.get("appearance", ""),
            urgency=data.get("urgency", "normal"),
            promised_at=data.get("promised_at"),
            estimate=data.get("estimate"),
            discount=data.get("discount"),
            warranty_days=data.get("warranty_days"),
            diagnosis=data.get("diagnosis", ""),
            technician=technician,
            comment=data.get("comment", ""),
        )
        return Response(
            RepairOrderDetailSerializer(
                selectors.orders_detail_queryset(user=request.user).get(pk=new_order.pk),
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=TransitionSerializer,
        responses={200: TransitionResponseSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["post"], url_path="transition")
    @replayable(access="get_object")
    def transition(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        serializer = TransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        updated = orders_service.transition(
            order=order,
            to_status=data["to_status"],
            user=request.user,
            comment=data.get("comment", ""),
            issued_with_debt=data.get("issued_with_debt", False),
            expected=data.get("expected"),
        )
        change = (
            updated.status_changes.select_related("user").order_by("-created_at", "-id").first()
        )
        return Response(
            {
                "id": updated.pk,
                "status": updated.status,
                "closure_type": updated.closure_type,
                "closed_at": updated.closed_at,
                "issued_with_debt": updated.issued_with_debt,
                "available_transitions": orders_service.available_transitions(
                    updated,
                    request.user,
                ),
                "status_change": StatusChangeSerializer(change).data if change else None,
            }
        )

    def check_bulk_access(self) -> None:
        serializer = BulkTransitionSerializer(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data["order_ids"]
        visible = selectors.orders_visible_to(user=self.request.user).filter(pk__in=ids)
        if visible.count() != len(ids):
            raise PermissionDenied("Проверьте доступ к заказам перед повторной выдачей.")

    @extend_schema(
        request=BulkTransitionSerializer,
        responses={200: BulkTransitionResponseSerializer},
        tags=["orders"],
    )
    @action(detail=False, methods=["post"], url_path="bulk-transition")
    @replayable(access="check_bulk_access")
    def bulk_transition(self, request: Request) -> Response:
        serializer = BulkTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = orders_service.bulk_transition(
            order_ids=data["order_ids"],
            to_status=data["to_status"],
            user=request.user,
            comment=data.get("comment", ""),
            issued_with_debt=data.get("issued_with_debt", False),
            expected=data.get("expected"),
        )
        return Response(result)

    @extend_schema(
        methods=["GET"],
        responses={200: PaymentSerializer(many=True)},
        tags=["orders"],
    )
    @extend_schema(
        methods=["POST"],
        request=PaymentCreateSerializer,
        responses={201: PaymentActionResponseSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["get", "post"], url_path="payments")
    @replayable(access="get_object")
    def payments(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        if request.method == "GET":
            items = order.payments.select_related("user", "cash_transaction").all()
            data = PaymentSerializer(items, many=True).data
            return Response({"count": len(data), "next": None, "previous": None, "results": data})

        serializer = PaymentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        payment = payments_service.pay_order(
            order=order,
            amount=data["amount"],
            method=data["method"],
            kind=data["kind"],
            user=request.user,
            comment=data.get("comment", ""),
        )
        payment = Payment.objects.select_related("user", "cash_transaction").get(pk=payment.pk)
        return Response(
            payment_action_payload(payment=payment, order=order),
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=RefundSerializer,
        responses={201: PaymentActionResponseSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["post"], url_path="refund")
    @replayable(access="get_object")
    def refund(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        serializer = RefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        payment = payments_service.refund_order(
            order=order,
            amount=data["amount"],
            method=data["method"],
            user=request.user,
            reason=data.get("reason", ""),
        )
        payment = Payment.objects.select_related("user", "cash_transaction").get(pk=payment.pk)
        return Response(
            payment_action_payload(payment=payment, order=order),
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        responses={200: StatusChangeSerializer(many=True)},
        tags=["orders"],
    )
    @action(detail=True, methods=["get"], url_path="history")
    def history(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        changes = list(selectors.status_history(order=order))
        data = StatusChangeSerializer(changes, many=True).data
        return Response({"count": len(data), "next": None, "previous": None, "results": data})

    @extend_schema(
        methods=["GET"],
        responses={200: OrderWorkSerializer(many=True)},
        tags=["orders"],
    )
    @extend_schema(
        methods=["POST"],
        request=OrderWorkBulkWriteSerializer,
        responses={201: OrderWorkSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["get", "post"], url_path="works")
    @replayable(access="get_object")
    def works(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        if request.method == "GET":
            items = order.works.select_related("work_type", "performer").all()
            data = OrderWorkSerializer(items, many=True).data
            return Response({"count": len(data), "next": None, "previous": None, "results": data})

        if isinstance(request.data, dict) and "items" in request.data:
            serializer = OrderWorkBulkWriteSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            resolved = [_resolve_work_item(row) for row in serializer.validated_data["items"]]
            created = works_service.add_works(order=order, items=resolved, user=request.user)
            ids = [item.pk for item in created]
            rows = OrderWork.objects.filter(pk__in=ids).select_related("work_type", "performer")
            return Response(
                {
                    "items": OrderWorkSerializer(rows, many=True).data,
                    "order": _order_money_payload(order=order),
                },
                status=status.HTTP_201_CREATED,
            )

        serializer = OrderWorkWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        work = works_service.add_work(
            order=order,
            user=request.user,
            **_resolve_work_item(data),
        )
        work = OrderWork.objects.select_related("work_type", "performer").get(pk=work.pk)
        return Response(OrderWorkSerializer(work).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        parameters=[OpenApiParameter("work_id", int, OpenApiParameter.PATH)],
        responses={204: None},
        tags=["orders"],
    )
    @action(detail=True, methods=["delete"], url_path=r"works/(?P<work_id>[0-9]+)")
    @replayable(access="get_object")
    def destroy_work(
        self,
        request: Request,
        pk: str | None = None,
        work_id: str | None = None,
    ) -> Response:
        order = self.get_object()
        work = get_object_or_404(OrderWork, pk=work_id, order=order)
        works_service.remove_work(order_work=work, user=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        methods=["GET"],
        responses={200: OrderPartSerializer(many=True)},
        tags=["orders"],
    )
    @extend_schema(
        methods=["POST"],
        request=OrderPartBulkWriteSerializer,
        responses={201: OrderPartSerializer(many=True)},
        tags=["orders"],
    )
    @action(detail=True, methods=["get", "post"], url_path="parts")
    @replayable(access="get_object")
    def parts(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        if request.method == "GET":
            items = order.parts.select_related("lot__part", "warehouse").all()
            data = OrderPartSerializer(items, many=True, context={"request": request}).data
            return Response({"count": len(data), "next": None, "previous": None, "results": data})

        if isinstance(request.data, dict) and "items" in request.data:
            serializer = OrderPartBulkWriteSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            resolved = [_resolve_part_item(row) for row in serializer.validated_data["items"]]
            created = parts_service.add_parts(order=order, items=resolved, user=request.user)
            ids = [item.pk for item in created]
            rows = OrderPart.objects.filter(pk__in=ids).select_related("lot__part", "warehouse")
            return Response(
                {
                    "items": OrderPartSerializer(
                        rows,
                        many=True,
                        context={"request": request},
                    ).data,
                    "order": _order_money_payload(order=order),
                },
                status=status.HTTP_201_CREATED,
            )

        serializer = OrderPartWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        created = parts_service.add_part(
            order=order,
            user=request.user,
            **_resolve_part_item(data),
        )
        ids = [item.pk for item in created]
        items = OrderPart.objects.filter(pk__in=ids).select_related("lot__part", "warehouse")
        payload = OrderPartSerializer(items, many=True, context={"request": request}).data
        if len(payload) == 1:
            return Response(payload[0], status=status.HTTP_201_CREATED)
        return Response(payload, status=status.HTTP_201_CREATED)

    @extend_schema(
        parameters=[OpenApiParameter("part_id", int, OpenApiParameter.PATH)],
        responses={204: None},
        tags=["orders"],
    )
    @action(detail=True, methods=["delete"], url_path=r"parts/(?P<part_id>[0-9]+)")
    @replayable(access="get_object")
    def destroy_part(
        self,
        request: Request,
        pk: str | None = None,
        part_id: str | None = None,
    ) -> Response:
        order = self.get_object()
        order_part = get_object_or_404(OrderPart, pk=part_id, order=order)
        parts_service.remove_part(order_part=order_part, user=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @extend_schema(
        parameters=[OpenApiParameter("part_id", int, OpenApiParameter.PATH)],
        request=OrderPartAlternativeSerializer,
        responses=OrderPartSerializer,
        tags=["orders"],
    )
    @action(detail=True, methods=["patch"], url_path=r"parts/(?P<part_id>[0-9]+)/alternative")
    def part_alternative(
        self, request: Request, pk: str | None = None, part_id: str | None = None
    ) -> Response:
        order = self.get_object()
        line = get_object_or_404(OrderPart.objects.select_related("lot"), pk=part_id, order=order)
        change = OrderPartAlternativeSerializer(data=request.data)
        change.is_valid(raise_exception=True)
        row = parts_service.set_used_alternative(
            order_part=line, user=request.user, alternative_id=change.validated_data["alternative"]
        )
        return Response(OrderPartSerializer(row, context={"request": request}).data)

    @extend_schema(
        methods=["GET"],
        responses={200: LoanerIssueSerializer(many=True)},
        tags=["orders"],
    )
    @extend_schema(
        methods=["POST"],
        request=LoanerIssueCreateSerializer,
        responses={201: LoanerIssueSerializer},
        tags=["orders"],
    )
    @action(detail=True, methods=["get", "post"], url_path="loaners")
    @replayable(access="get_object")
    def loaners(self, request: Request, pk: str | None = None) -> Response:
        order = self.get_object()
        if request.method == "GET":
            items = order.loaner_issues.select_related("item").all()
            data = LoanerIssueSerializer(items, many=True).data
            return Response({"count": len(data), "results": data})

        serializer = LoanerIssueCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        item = get_object_or_404(LoanerItem, pk=data["item_id"])
        issue = issues_service.issue(
            order=order,
            item=item,
            deposit_amount=data["deposit_amount"],
            due_date=data["due_date"],
            user=request.user,
            method=data.get("method", "cash"),
        )
        payload = serialize_loaner_issue(issue)
        payload.update(order_money_block(order=order))
        return Response(payload, status=status.HTTP_201_CREATED)

    @extend_schema(responses=ReviewSerializer, tags=["orders"])
    @action(detail=True, methods=["get"], filter_backends=[])
    def reconciliation(self, request, pk=None):
        return Response(review.review(self.get_object(), request.user))

    @extend_schema(request=FollowSerializer, responses={204: None}, tags=["orders"])
    @action(detail=True, methods=["post"], filter_backends=[])
    def follow(self, request, pk=None):
        serializer = FollowSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        review.follow(self.get_object(), request.user, **serializer.validated_data)
        return Response(status=204)

    @extend_schema(request=RemovedSerializer, responses={201: RemovedSerializer}, tags=["orders"])
    @action(detail=True, methods=["post"], filter_backends=[])
    @replayable(access="get_object")
    def removed(self, request, pk=None):
        serializer = RemovedSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        row = review.record_removed(self.get_object(), request.user, **serializer.validated_data)
        return Response(RemovedSerializer(row).data, status=201)

    @extend_schema(
        responses={200: BoardResponseSerializer},
        tags=["orders"],
    )
    @action(detail=False, methods=["get"], url_path="board")
    def board(self, request: Request) -> Response:
        qs = self.filter_queryset(selectors.orders_for_board(user=request.user))
        # Доска без пагинации: группировка по статусам жизненного цикла.
        by_status: dict[str, list] = {value: [] for value, _label in OrderStatus.choices}
        for order in qs:
            by_status.setdefault(order.status, []).append(
                {
                    "id": order.pk,
                    "number": order.number,
                    "client_name": order.client.name,
                    "promised_at": order.promised_at,
                    "timing": review.timing(order),
                    "is_overdue": selectors.is_overdue(order=order),
                    "urgency": order.urgency,
                    "technician_name": (
                        order.technician.full_name if order.technician_id else None
                    ),
                }
            )
        columns = [
            {"status": value, "label": label, "orders": by_status.get(value, [])}
            for value, label in OrderStatus.choices
        ]
        return Response({"columns": columns})

    @extend_schema(
        responses={200: TechnicianOptionSerializer(many=True)},
        tags=["orders"],
    )
    @action(detail=False, methods=["get"], url_path="technicians", pagination_class=None)
    def technicians(self, request: Request) -> Response:
        """Активные мастера для поля назначения и фильтра списка."""
        rows = [
            {
                "id": user.pk,
                "username": user.username,
                "full_name": user.full_name or user.username,
            }
            for user in account_selectors.list_active_technicians()
        ]
        return Response(rows)
