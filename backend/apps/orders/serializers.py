from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.models import User
from apps.equipment.models import BoardRevision, EquipmentModel, EquipmentRevision, FaultCode
from apps.orders import selectors
from apps.orders.models import (
    OrderPart,
    OrderUrgency,
    OrderWork,
    RepairOrder,
    StatusChange,
    WorkType,
)
from apps.warehouse.models import StorageLocation
from apps.warehouse.permissions import user_can_view_cost


def _money(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class WorkTypeSerializer(serializers.ModelSerializer):
    price = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)

    class Meta:
        model = WorkType
        fields = (
            "id",
            "name",
            "price",
            "default_duration",
            "category",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


class WorkTypeWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    default_duration = serializers.IntegerField(required=False, min_value=0, default=0)
    category = serializers.CharField(max_length=128, required=False, allow_blank=True, default="")
    is_active = serializers.BooleanField(required=False, default=True)


class WorkTypeUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        coerce_to_string=True,
    )
    default_duration = serializers.IntegerField(required=False, min_value=0)
    category = serializers.CharField(max_length=128, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class OrderWorkSerializer(serializers.ModelSerializer):
    work_type = serializers.IntegerField(source="work_type_id", read_only=True)
    work_type_name = serializers.CharField(source="work_type.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    performer = serializers.IntegerField(source="performer_id", read_only=True, allow_null=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = OrderWork
        fields = (
            "id",
            "created_at",
            "work_type",
            "work_type_name",
            "duration_minutes",
            "quantity",
            "price",
            "discount",
            "performer",
            "line_total",
        )
        read_only_fields = fields

    def get_line_total(self, obj: OrderWork) -> str:
        return _money(obj.quantity * obj.price - obj.discount) or "0.00"


class OrderPartSerializer(serializers.ModelSerializer):
    lot = serializers.IntegerField(source="lot_id", read_only=True)
    part = serializers.IntegerField(source="lot.part_id", read_only=True)
    part_article = serializers.CharField(source="lot.part.article", read_only=True)
    part_name = serializers.CharField(source="lot.part.name", read_only=True)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    price = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    unit_cost = serializers.SerializerMethodField()
    warehouse = serializers.IntegerField(source="warehouse_id", read_only=True)
    line_total = serializers.SerializerMethodField()

    class Meta:
        model = OrderPart
        fields = (
            "id",
            "created_at",
            "lot",
            "part",
            "part_article",
            "part_name",
            "quantity",
            "price",
            "unit_cost",
            "is_consignment",
            "warehouse",
            "reservation",
            "alternative",
            "line_total",
        )
        read_only_fields = fields

    def get_unit_cost(self, obj: OrderPart) -> str | None:
        request = self.context.get("request")
        user = getattr(request, "user", None) if request is not None else None
        if not user_can_view_cost(user):
            return None
        return _money(obj.unit_cost)

    def get_line_total(self, obj: OrderPart) -> str:
        return _money(obj.quantity * obj.price) or "0.00"


class StatusChangeSerializer(serializers.ModelSerializer):
    user = serializers.IntegerField(source="user_id", read_only=True)
    user_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = StatusChange
        fields = (
            "id",
            "from_status",
            "to_status",
            "user",
            "user_name",
            "created_at",
            "comment",
        )
        read_only_fields = fields


class TimingSerializer(serializers.Serializer):
    hours = serializers.IntegerField()
    limit = serializers.IntegerField(allow_null=True)
    late = serializers.BooleanField()
    owner = serializers.CharField()
    action = serializers.CharField()
    callback_due = serializers.BooleanField()
    callback = serializers.DateField(allow_null=True)


class RepairOrderListSerializer(serializers.ModelSerializer):
    timing = serializers.SerializerMethodField()

    @extend_schema_field(TimingSerializer)
    def get_timing(self, obj):
        from apps.orders.services.review import timing

        return timing(obj)

    client = serializers.IntegerField(source="client_id", read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    device = serializers.IntegerField(source="device_id", read_only=True)
    device_label = serializers.SerializerMethodField()
    equipment_revision_code = serializers.CharField(
        source="equipment_revision.code", allow_null=True, read_only=True
    )
    technician = serializers.IntegerField(source="technician_id", read_only=True, allow_null=True)
    technician_name = serializers.SerializerMethodField()
    receptionist = serializers.IntegerField(source="receptionist_id", read_only=True)
    is_overdue = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()
    debt = serializers.SerializerMethodField()

    class Meta:
        model = RepairOrder
        fields = (
            "id",
            "number",
            "status",
            "client",
            "client_name",
            "device",
            "device_label",
            "equipment_revision_code",
            "technician",
            "technician_name",
            "receptionist",
            "accepted_at",
            "promised_at",
            "closed_at",
            "urgency",
            "barcode",
            "timing",
            "is_overdue",
            "total",
            "paid",
            "debt",
        )
        read_only_fields = fields

    def _list_total(self, obj: RepairOrder) -> Decimal:
        works = getattr(obj, "_works_total", None)
        parts = getattr(obj, "_parts_total", None)
        loaners = getattr(obj, "_loaner_total", None)
        if works is not None and parts is not None and loaners is not None:
            return selectors.calculate_order_total(
                works=works,
                parts=parts,
                loaners=loaners,
                discount=obj.discount,
            )
        return selectors.order_totals(order=obj).total

    def _list_paid(self, obj: RepairOrder) -> Decimal:
        paid_in = getattr(obj, "_paid_in", None)
        refunds = getattr(obj, "_refunds", None)
        if paid_in is not None and refunds is not None:
            return Decimal(str(paid_in)) - Decimal(str(refunds))
        return selectors.order_paid(order=obj)

    def _list_deposit(self, obj: RepairOrder) -> Decimal:
        deposit = getattr(obj, "_deposit_applied", None)
        if deposit is not None:
            return Decimal(str(deposit))
        return selectors.order_deposit_applied(order=obj)

    def get_device_label(self, obj: RepairOrder) -> str:
        return selectors.device_label(device=obj.device)

    def get_technician_name(self, obj: RepairOrder) -> str | None:
        if obj.technician_id is None:
            return None
        return obj.technician.full_name

    def get_is_overdue(self, obj: RepairOrder) -> bool:
        return selectors.is_overdue(order=obj)

    def get_total(self, obj: RepairOrder) -> str:
        return _money(self._list_total(obj)) or "0.00"

    def get_paid(self, obj: RepairOrder) -> str:
        return _money(self._list_paid(obj)) or "0.00"

    def get_debt(self, obj: RepairOrder) -> str:
        # BR-19: total − paid − deposit_applied.
        debt = self._list_total(obj) - self._list_paid(obj) - self._list_deposit(obj)
        return _money(debt) or "0.00"


class OrderNavigationSerializer(serializers.Serializer):
    routes = serializers.DictField(child=serializers.ListField(child=serializers.CharField()))
    blocked = serializers.DictField(child=serializers.CharField())
    can_issue_with_debt = serializers.BooleanField()


class RepairOrderDetailSerializer(serializers.ModelSerializer):
    navigation = serializers.SerializerMethodField()
    receptionist_name = serializers.CharField(source="receptionist.full_name", read_only=True)
    client = serializers.IntegerField(source="client_id", read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    client_phone = serializers.CharField(source="client.phone", read_only=True)
    device = serializers.IntegerField(source="device_id", read_only=True)
    device_label = serializers.SerializerMethodField()
    equipment_model_name = serializers.CharField(
        source="equipment_model.name", allow_null=True, read_only=True
    )
    equipment_revision_code = serializers.CharField(
        source="equipment_revision.code", allow_null=True, read_only=True
    )
    board_pcb_code = serializers.CharField(
        source="board_revision.pcb_code", allow_null=True, read_only=True
    )
    fault_code_label = serializers.CharField(
        source="fault_code.code", allow_null=True, read_only=True
    )
    device_location_code = serializers.CharField(
        source="device_location.code", allow_null=True, read_only=True
    )
    device_serial_number = serializers.CharField(source="device.serial_number", read_only=True)
    receptionist = serializers.IntegerField(source="receptionist_id", read_only=True)
    technician = serializers.IntegerField(source="technician_id", read_only=True, allow_null=True)
    technician_name = serializers.SerializerMethodField()
    estimate = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        coerce_to_string=True,
        allow_null=True,
    )
    discount = serializers.DecimalField(max_digits=12, decimal_places=2, coerce_to_string=True)
    works = OrderWorkSerializer(many=True, read_only=True)
    parts = OrderPartSerializer(many=True, read_only=True)
    available_transitions = serializers.SerializerMethodField()
    works_total = serializers.SerializerMethodField()
    parts_total = serializers.SerializerMethodField()
    loaner_total = serializers.SerializerMethodField()
    total = serializers.SerializerMethodField()
    cost_total = serializers.SerializerMethodField()
    margin = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()
    deposit_applied = serializers.SerializerMethodField()
    debt = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    is_readonly = serializers.SerializerMethodField()
    warranty_of = serializers.IntegerField(source="warranty_of_id", read_only=True, allow_null=True)
    warranty_of_number = serializers.SerializerMethodField()
    warranty_children_count = serializers.SerializerMethodField()

    class Meta:
        model = RepairOrder
        fields = (
            "id",
            "number",
            "status",
            "closure_type",
            "client",
            "client_name",
            "client_phone",
            "device",
            "device_label",
            "device_serial_number",
            "equipment_model",
            "equipment_model_name",
            "equipment_revision",
            "equipment_revision_code",
            "board_revision",
            "board_pcb_code",
            "fault_code",
            "fault_code_label",
            "device_location",
            "device_location_code",
            "receptionist",
            "technician",
            "technician_name",
            "accepted_at",
            "promised_at",
            "closed_at",
            "defect_declared",
            "completeness",
            "appearance",
            "diagnosis",
            "urgency",
            "estimate",
            "discount",
            "warranty_days",
            "warranty_of",
            "warranty_of_number",
            "warranty_children_count",
            "barcode",
            "issued_with_debt",
            "works",
            "parts",
            "navigation",
            "receptionist_name",
            "available_transitions",
            "works_total",
            "parts_total",
            "loaner_total",
            "total",
            "cost_total",
            "margin",
            "paid",
            "deposit_applied",
            "debt",
            "is_overdue",
            "is_readonly",
        )
        read_only_fields = fields

    def _totals(self, obj: RepairOrder):
        cached = getattr(obj, "_api_totals", None)
        if cached is not None:
            return cached
        totals = selectors.order_totals(order=obj)
        obj._api_totals = totals  # noqa: SLF001
        return totals

    def _summary(self, obj: RepairOrder) -> selectors.OrderMoney:
        if getattr(self, "_summary_order", None) is not obj:
            self._order_money = selectors.order_money(order=obj, totals=self._totals(obj))
            self._summary_order = obj
        return self._order_money

    def _request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None) if request is not None else None

    def get_device_label(self, obj: RepairOrder) -> str:
        return selectors.device_label(device=obj.device)

    def get_technician_name(self, obj: RepairOrder) -> str | None:
        if obj.technician_id is None:
            return None
        return obj.technician.full_name

    @extend_schema_field(OrderNavigationSerializer)
    def get_navigation(self, obj: RepairOrder) -> dict:
        from apps.orders.services import orders as orders_service

        user = self._request_user()
        if user is None:
            return {"routes": {}, "blocked": {}, "can_issue_with_debt": False}
        if getattr(self, "_navigation_order", None) is not obj:
            self._navigation = orders_service.order_navigation(
                obj, user, debt=self._summary(obj).debt
            )
            self._navigation_order = obj
        return self._navigation

    def get_available_transitions(self, obj: RepairOrder) -> list[str]:
        navigation = self.get_navigation(obj)
        return [
            target
            for target in navigation["routes"].get(obj.status, [])
            if target not in navigation["blocked"]
        ]

    def get_works_total(self, obj: RepairOrder) -> str:
        return _money(self._totals(obj).works_total) or "0.00"

    def get_parts_total(self, obj: RepairOrder) -> str:
        return _money(self._totals(obj).parts_total) or "0.00"

    def get_loaner_total(self, obj: RepairOrder) -> str:
        return _money(self._totals(obj).loaner_total) or "0.00"

    def get_total(self, obj: RepairOrder) -> str:
        return _money(self._totals(obj).total) or "0.00"

    def get_cost_total(self, obj: RepairOrder) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(self._totals(obj).cost_total)

    def get_margin(self, obj: RepairOrder) -> str | None:
        if not user_can_view_cost(self._request_user()):
            return None
        return _money(self._totals(obj).margin)

    def get_paid(self, obj: RepairOrder) -> str:
        return _money(self._summary(obj).paid) or "0.00"

    def get_deposit_applied(self, obj: RepairOrder) -> str:
        return _money(self._summary(obj).deposit_applied) or "0.00"

    def get_debt(self, obj: RepairOrder) -> str:
        return _money(self._summary(obj).debt) or "0.00"

    def get_is_overdue(self, obj: RepairOrder) -> bool:
        return selectors.is_overdue(order=obj)

    def get_is_readonly(self, obj: RepairOrder) -> bool:
        return obj.closed_at is not None

    def get_warranty_of_number(self, obj: RepairOrder) -> str | None:
        if obj.warranty_of_id is None:
            return None
        return obj.warranty_of.number

    def get_warranty_children_count(self, obj: RepairOrder) -> int:
        return obj.warranty_children.count()


class DeviceLocationWriteSerializer(serializers.Serializer):
    device_location = serializers.PrimaryKeyRelatedField(
        queryset=StorageLocation.objects.all(),
        required=False,
        allow_null=True,
    )


class OrderEquipmentWriteSerializer(DeviceLocationWriteSerializer):
    equipment_model = serializers.PrimaryKeyRelatedField(
        queryset=EquipmentModel.objects.all(), required=False, allow_null=True
    )
    equipment_revision = serializers.PrimaryKeyRelatedField(
        queryset=EquipmentRevision.objects.all(), required=False, allow_null=True
    )
    board_revision = serializers.PrimaryKeyRelatedField(
        queryset=BoardRevision.objects.all(), required=False, allow_null=True
    )
    fault_code = serializers.PrimaryKeyRelatedField(
        queryset=FaultCode.objects.all(), required=False, allow_null=True
    )


class DeviceLocationOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = StorageLocation
        fields = ("id", "code", "name", "kind")
        read_only_fields = fields


class RepairOrderCreateSerializer(DeviceLocationWriteSerializer):
    client = serializers.IntegerField()
    device = serializers.IntegerField()
    defect_declared = serializers.CharField(required=False, allow_blank=True, default="")
    completeness = serializers.CharField(required=False, allow_blank=True, default="")
    appearance = serializers.CharField(required=False, allow_blank=True, default="")
    urgency = serializers.ChoiceField(
        choices=OrderUrgency.choices,
        required=False,
        default=OrderUrgency.NORMAL,
    )
    promised_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    estimate = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    # Без default: сервис подставляет CompanySettings.default_warranty_days (BR-20).
    warranty_days = serializers.IntegerField(required=False, min_value=0)
    diagnosis = serializers.CharField(required=False, allow_blank=True, default="")
    technician = serializers.IntegerField(required=False, allow_null=True, default=None)


class RepairOrderCreateItemSerializer(DeviceLocationWriteSerializer):
    # Пропущенное поле наследуется от группы, явный null сбрасывает значение.
    technician = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.all(), required=False, allow_null=True
    )
    promised_at = serializers.DateTimeField(required=False, allow_null=True)
    estimate = serializers.DecimalField(
        max_digits=12, decimal_places=2, allow_null=True, required=False, coerce_to_string=True
    )
    device = serializers.IntegerField()
    defect_declared = serializers.CharField(required=False, allow_blank=True, default="")
    completeness = serializers.CharField(required=False, allow_blank=True, default="")
    appearance = serializers.CharField(required=False, allow_blank=True, default="")


class RepairOrderBulkResultSerializer(serializers.Serializer):
    items = RepairOrderDetailSerializer(many=True)


class RepairOrderBulkCreateSerializer(serializers.Serializer):
    client = serializers.IntegerField()
    items = RepairOrderCreateItemSerializer(many=True)
    urgency = serializers.ChoiceField(
        choices=OrderUrgency.choices,
        required=False,
        default=OrderUrgency.NORMAL,
    )
    promised_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    estimate = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    warranty_days = serializers.IntegerField(required=False, min_value=0)
    diagnosis = serializers.CharField(required=False, allow_blank=True, default="")
    technician = serializers.IntegerField(required=False, allow_null=True, default=None)

    def validate_items(self, value: list) -> list:
        if not value:
            raise serializers.ValidationError("Добавьте хотя бы одну позицию")
        return value


class OpenWarrantyReturnSerializer(serializers.Serializer):
    defect_declared = serializers.CharField(required=False, allow_blank=True, default="")
    completeness = serializers.CharField(required=False, allow_blank=True, default="")
    appearance = serializers.CharField(required=False, allow_blank=True, default="")
    urgency = serializers.ChoiceField(
        choices=OrderUrgency.choices,
        required=False,
        default=OrderUrgency.NORMAL,
    )
    promised_at = serializers.DateTimeField(required=False, allow_null=True, default=None)
    estimate = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    warranty_days = serializers.IntegerField(required=False, min_value=0)
    diagnosis = serializers.CharField(required=False, allow_blank=True, default="")
    technician = serializers.IntegerField(required=False, allow_null=True, default=None)
    comment = serializers.CharField(required=False, allow_blank=True, default="")


class RepairOrderUpdateSerializer(serializers.Serializer):
    defect_declared = serializers.CharField(required=False, allow_blank=True)
    diagnosis = serializers.CharField(required=False, allow_blank=True)
    promised_at = serializers.DateTimeField(required=False, allow_null=True)
    urgency = serializers.ChoiceField(choices=OrderUrgency.choices, required=False)
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        coerce_to_string=True,
    )
    estimate = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        coerce_to_string=True,
    )
    completeness = serializers.CharField(required=False, allow_blank=True)
    appearance = serializers.CharField(required=False, allow_blank=True)
    warranty_days = serializers.IntegerField(required=False, min_value=0)


class AssignTechnicianSerializer(serializers.Serializer):
    technician = serializers.IntegerField()


class OrderConfirmationSerializer(serializers.Serializer):
    status = serializers.CharField()
    client = serializers.IntegerField(min_value=1)
    total = serializers.DecimalField(max_digits=30, decimal_places=2)
    debt = serializers.DecimalField(max_digits=30, decimal_places=2)


class TransitionSerializer(serializers.Serializer):
    expected = OrderConfirmationSerializer(required=False)
    to_status = serializers.CharField()
    comment = serializers.CharField(required=False, allow_blank=True, default="")
    issued_with_debt = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict) -> dict:
        if attrs.get("issued_with_debt") and not str(attrs.get("comment", "")).strip():
            raise serializers.ValidationError(
                {"comment": ["При выдаче с долгом укажите комментарий"]},
            )
        return attrs


class TransitionResponseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    status = serializers.CharField()
    closure_type = serializers.CharField()
    closed_at = serializers.DateTimeField(allow_null=True)
    issued_with_debt = serializers.BooleanField()
    available_transitions = serializers.ListField(child=serializers.CharField())
    status_change = StatusChangeSerializer()


class OrderWorkWriteSerializer(serializers.Serializer):
    work_type = serializers.IntegerField()
    duration_minutes = serializers.IntegerField(
        min_value=0, max_value=32767, required=False, allow_null=True
    )
    quantity = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        required=False,
        default="1",
        coerce_to_string=True,
    )
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )
    discount = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        default="0.00",
        coerce_to_string=True,
    )
    performer = serializers.IntegerField(required=False, allow_null=True, default=None)


class OrderWorkBulkWriteSerializer(serializers.Serializer):
    items = OrderWorkWriteSerializer(many=True)

    def validate_items(self, value: list) -> list:
        if not value:
            raise serializers.ValidationError("Добавьте хотя бы одну позицию")
        return value


class OrderPartWriteSerializer(serializers.Serializer):
    lot = serializers.IntegerField(required=False, allow_null=True, default=None)
    part = serializers.IntegerField(required=False, allow_null=True, default=None)
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, coerce_to_string=True)
    warehouse = serializers.IntegerField(required=False, allow_null=True, default=None)
    price = serializers.DecimalField(
        max_digits=12,
        decimal_places=2,
        required=False,
        allow_null=True,
        default=None,
        coerce_to_string=True,
    )


class OrderPartBulkWriteSerializer(serializers.Serializer):
    items = OrderPartWriteSerializer(many=True)

    def validate_items(self, value: list) -> list:
        if not value:
            raise serializers.ValidationError("Добавьте хотя бы одну позицию")
        return value


class OrderPartAlternativeSerializer(serializers.Serializer):
    alternative = serializers.IntegerField(min_value=1, max_value=2**63 - 1, allow_null=True)


class BulkTransitionSerializer(serializers.Serializer):
    expected = serializers.DictField(child=OrderConfirmationSerializer(), required=False)
    order_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        allow_empty=False,
    )
    to_status = serializers.CharField()
    comment = serializers.CharField(required=False, allow_blank=True, default="")
    issued_with_debt = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict) -> dict:
        if attrs.get("issued_with_debt") and not str(attrs.get("comment", "")).strip():
            raise serializers.ValidationError(
                {"comment": ["При выдаче с долгом укажите комментарий"]},
            )
        # Уникальные id с сохранением порядка первого вхождения.
        seen: set[int] = set()
        unique_ids: list[int] = []
        for order_id in attrs["order_ids"]:
            if order_id not in seen:
                seen.add(order_id)
                unique_ids.append(order_id)
        if "expected" in attrs and set(attrs["expected"]) != {str(pk) for pk in unique_ids}:
            raise serializers.ValidationError(
                {"expected": ["Подтвердите данные всех выбранных заказов."]}
            )
        attrs["order_ids"] = unique_ids
        return attrs


class BulkTransitionFailureSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    detail = serializers.CharField()
    code = serializers.CharField()
    rule = serializers.CharField()


class BulkTransitionResponseSerializer(serializers.Serializer):
    succeeded = serializers.ListField(child=serializers.IntegerField())
    failed = BulkTransitionFailureSerializer(many=True)


class OrderLinesMoneySerializer(serializers.Serializer):
    works_total = serializers.CharField()
    parts_total = serializers.CharField()
    total = serializers.CharField()
    paid = serializers.CharField()
    debt = serializers.CharField()


class OrderWorksBulkResponseSerializer(serializers.Serializer):
    items = OrderWorkSerializer(many=True)
    order = OrderLinesMoneySerializer()


class OrderPartsBulkResponseSerializer(serializers.Serializer):
    items = OrderPartSerializer(many=True)
    order = OrderLinesMoneySerializer()


class FollowSerializer(serializers.Serializer):
    next_action = serializers.CharField(max_length=180, allow_blank=True)
    callback_on = serializers.DateField(allow_null=True)


class RemovedSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=180)
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    fate = serializers.ChoiceField(choices=["return", "check", "transfer"])
    basis = serializers.CharField(max_length=180, allow_blank=True, default="")


class ReviewSerializer(FollowSerializer):
    gaps = serializers.ListField(child=serializers.CharField())
    message = serializers.CharField()
    plan = serializers.ListField(child=serializers.DictField())
    rows = serializers.ListField(child=serializers.DictField())
    installed = serializers.ListField(child=serializers.DictField())
    original = serializers.ListField(child=serializers.DictField())
    removed = RemovedSerializer(many=True)


class BoardOrderSerializer(serializers.Serializer):
    timing = TimingSerializer()
    id = serializers.IntegerField()
    number = serializers.CharField()
    client_name = serializers.CharField()
    promised_at = serializers.DateTimeField(allow_null=True)
    is_overdue = serializers.BooleanField()
    urgency = serializers.CharField()
    technician_name = serializers.CharField(allow_null=True)


class BoardColumnSerializer(serializers.Serializer):
    status = serializers.CharField()
    label = serializers.CharField()
    orders = BoardOrderSerializer(many=True)


class BoardResponseSerializer(serializers.Serializer):
    columns = BoardColumnSerializer(many=True)


class TechnicianOptionSerializer(serializers.Serializer):
    """Краткий список мастеров для приёмки / фильтра (не управление сотрудниками)."""

    id = serializers.IntegerField()
    username = serializers.CharField()
    full_name = serializers.CharField()
