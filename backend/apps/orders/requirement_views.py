from __future__ import annotations

from collections import defaultdict
from decimal import Decimal

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.clients.models import Warehouse
from apps.common.idempotency import replayable
from apps.orders.permissions import CanReserveForOrder, CanViewOrder, CanWriteOrderParts
from apps.orders.requirement_serializers import (
    QuickConsumeSerializer,
    RequirementSerializer,
    RequirementWriteSerializer,
    ReservationActionResultSerializer,
    ReservationActionSerializer,
    ReserveForRequirementSerializer,
    StockReservationSerializer,
)
from apps.orders.selectors import get_order_for_user
from apps.orders.serializers import OrderPartSerializer
from apps.orders.services import requirements
from apps.warehouse.models import Part, StockLot, StockReservation, StorageLocation
from apps.warehouse.permissions import CanOperateStock
from apps.warehouse.repair_catalog_serializers import KitApplySerializer

ACTIONS = ("issue", "use", "release", "return", "scrap", "quarantine")
DEPOT_ACTIONS = {"issue", "return", "scrap", "quarantine"}


def _with_reservations(rows):
    rows = list(rows)
    ids = [requirements.requirement_ref(item) for item in rows]
    matches = defaultdict(list)
    reservations = StockReservation.objects.filter(document_ref__in=ids).select_related(
        "lot",
        "location__warehouse",
        "repair_location",
    )
    for reservation in reservations:
        matches[reservation.document_ref].append(reservation)
    for item in rows:
        stock_reservations = matches[requirements.requirement_ref(item)]
        item.stock_reservations = stock_reservations
        item.outstanding = (
            item.quantity
            - sum(
                (row.reserved + row.issued + row.used for row in stock_reservations), Decimal("0")
            )
            if item.cancelled_at is None
            else Decimal("0")
        )
    return rows


class RequirementAccessView(APIView):
    def visible_order(self):
        order = get_order_for_user(order_id=self.kwargs["order_id"], user=self.request.user)
        if order is None:
            raise Http404("Заказ не найден.")
        return order

    def visible_requirement(self):
        return get_object_or_404(
            self.visible_order().part_requirements.select_related("part"),
            pk=self.kwargs["requirement_id"],
        )


class RequirementListView(RequirementAccessView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [CanViewOrder(), CanWriteOrderParts()]
        return [CanViewOrder()]

    @extend_schema(responses=RequirementSerializer(many=True), tags=["part-requirements"])
    def get(self, request, order_id):
        order = self.visible_order()
        rows = _with_reservations(order.part_requirements.select_related("part"))
        return Response(RequirementSerializer(rows, many=True).data)

    @extend_schema(
        request=RequirementWriteSerializer,
        responses={201: RequirementSerializer},
        tags=["part-requirements"],
    )
    @replayable(access="visible_order")
    def post(self, request, order_id):
        order = self.visible_order()
        serializer = RequirementWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        item = requirements.create_requirement(
            order=order,
            part=get_object_or_404(Part, pk=data["part"]),
            user=request.user,
            quantity=data["quantity"],
            comment=data.get("comment", ""),
        )
        item = _with_reservations([item])[0]
        return Response(RequirementSerializer(item).data, status=status.HTTP_201_CREATED)


class KitApplyView(RequirementAccessView):
    permission_classes = [CanViewOrder, CanWriteOrderParts]

    @extend_schema(request=KitApplySerializer, responses={201: RequirementSerializer(many=True)})
    @replayable(access="visible_order")
    def post(self, request, order_id):
        order = self.visible_order()
        serializer = KitApplySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows = requirements.create_from_kit(
            order=order, user=request.user, **serializer.validated_data
        )
        return Response(
            RequirementSerializer(_with_reservations(rows), many=True).data,
            status=status.HTTP_201_CREATED,
        )


class RequirementCancelView(RequirementAccessView):
    permission_classes = [CanViewOrder, CanWriteOrderParts]

    @extend_schema(request=None, responses={200: RequirementSerializer}, tags=["part-requirements"])
    @replayable(access="visible_requirement")
    def post(self, request, order_id, requirement_id):
        result = requirements.cancel_requirement(
            requirement=self.visible_requirement(), user=request.user
        )
        return Response(RequirementSerializer(_with_reservations([result])[0]).data)


class RequirementReserveView(RequirementAccessView):
    permission_classes = [CanViewOrder, CanReserveForOrder]

    @staticmethod
    def resolve(data):
        params = dict(data)
        for field, model in (
            ("lot", StockLot),
            ("warehouse", Warehouse),
            ("location", StorageLocation),
        ):
            if field in params:
                params[field] = get_object_or_404(model, pk=params[field])
        return params

    @extend_schema(
        request=ReserveForRequirementSerializer,
        responses={201: StockReservationSerializer(many=True)},
        tags=["part-requirements"],
    )
    @replayable(access="visible_requirement")
    def post(self, request, order_id, requirement_id):
        item = self.visible_requirement()
        serializer = ReserveForRequirementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = requirements.reserve_for_requirement(
            requirement=item,
            user=request.user,
            **self.resolve(serializer.validated_data),
        )
        return Response(
            StockReservationSerializer(result, many=True).data, status=status.HTTP_201_CREATED
        )


class QuickConsumeView(RequirementReserveView):
    @extend_schema(
        request=QuickConsumeSerializer,
        responses={201: OrderPartSerializer(many=True)},
        tags=["part-requirements"],
    )
    @replayable(access="visible_requirement")
    def post(self, request, order_id, requirement_id):
        item = self.visible_requirement()
        serializer = QuickConsumeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        params = self.resolve(serializer.validated_data)
        params.setdefault("price", None)
        result = requirements.reserve_and_use(requirement=item, user=request.user, **params)
        return Response(
            OrderPartSerializer(result, many=True, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class StockReservationActionView(RequirementAccessView):
    def get_permissions(self):
        operation = self.kwargs.get("operation")
        if operation in DEPOT_ACTIONS:
            return [CanViewOrder(), CanOperateStock()]
        if operation == "release":
            return [CanViewOrder(), CanReserveForOrder()]
        return [CanViewOrder(), CanWriteOrderParts()]

    def visible_reservation(self):
        item = self.visible_requirement()
        return get_object_or_404(
            StockReservation,
            pk=self.kwargs["reservation_id"],
            document_ref=requirements.requirement_ref(item),
        )

    @extend_schema(
        request=ReservationActionSerializer,
        responses=ReservationActionResultSerializer,
        parameters=[
            OpenApiParameter("operation", str, location=OpenApiParameter.PATH, enum=ACTIONS)
        ],
        tags=["part-requirements"],
    )
    @replayable(access="visible_reservation")
    def post(self, request, order_id, requirement_id, reservation_id, operation):
        if operation not in ACTIONS:
            raise Http404("Операция не найдена.")
        item = self.visible_requirement()
        reservation = self.visible_reservation()
        serializer = ReservationActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        args = {
            "requirement": item,
            "reservation": reservation,
            "quantity": data["quantity"],
            "user": request.user,
        }
        part = None
        if operation == "issue":
            result = requirements.give_out(**args)
        elif operation == "use":
            result, part = requirements.use(**args, price=data.get("price"))
        else:
            result = requirements.resolve(
                **args, operation=operation, reason=data.get("reason", "")
            )
        payload = {"reservation": result}
        if part is not None:
            payload["part"] = part
        return Response(
            ReservationActionResultSerializer(payload, context={"request": request}).data
        )
