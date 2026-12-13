"""Клиентские отчёты: склады клиента, история ремонтов, давальческие."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from django.db.models import QuerySet

from apps.orders.models import RepairOrder
from apps.orders.selectors import orders_visible_to
from apps.reports.selectors.common import ReportPeriod, as_aware_bounds
from apps.warehouse import selectors as warehouse_selectors
from apps.warehouse.models import StockMovement

if TYPE_CHECKING:
    from apps.accounts.models import User
    from apps.clients.models import Client, Device, Warehouse


@dataclass(frozen=True, slots=True)
class ClientRepairHistoryRow:
    order_id: int
    number: str
    status: str
    device_id: int
    device_label: str
    accepted_at: datetime
    closed_at: datetime | None
    site_id: int | None
    site_name: str | None


def client_stock(
    *,
    client: Client,
    warehouse: Warehouse | None = None,
) -> list[warehouse_selectors.ClientStockRow]:
    """Остатки давальческих партий клиента — обёртка над warehouse.selectors."""
    return warehouse_selectors.client_stock(client=client, warehouse=warehouse)


def client_movements(
    *,
    client: Client,
    period: ReportPeriod | None = None,
    warehouse: Warehouse | None = None,
) -> QuerySet[StockMovement]:
    """Движение по складам клиента за период."""
    bounds = as_aware_bounds(period) if period is not None else (None, None)
    period_tuple = None
    if bounds[0] is not None or bounds[1] is not None:
        # warehouse.selectors ожидает полный tuple или None.
        from django.utils import timezone as dj_tz

        start = bounds[0]
        end = bounds[1] or dj_tz.now()
        if start is None:
            start = datetime(1970, 1, 1, tzinfo=dj_tz.get_current_timezone())
        period_tuple = (start, end)
    return warehouse_selectors.client_movements(
        client=client,
        period=period_tuple,
        warehouse=warehouse,
    )


def client_repair_history(
    *,
    client: Client,
    device: Device | None = None,
    site_id: int | None = None,
    user: User | None = None,
) -> list[ClientRepairHistoryRow]:
    """История ремонтов оборудования клиента (по объектам/устройствам)."""
    orders = RepairOrder.objects.all() if user is None else orders_visible_to(user=user)
    qs = (
        orders.filter(client=client)
        .select_related("device", "device__site")
        .order_by("-accepted_at", "-id")
    )
    if device is not None:
        qs = qs.filter(device=device)
    if site_id is not None:
        qs = qs.filter(device__site_id=site_id)

    rows: list[ClientRepairHistoryRow] = []
    for order in qs:
        device_obj = order.device
        label_parts = [
            device_obj.kind,
            device_obj.brand,
            device_obj.model,
            device_obj.serial_number,
        ]
        label = " ".join(p for p in label_parts if p).strip() or f"Device #{device_obj.pk}"
        site = device_obj.site
        rows.append(
            ClientRepairHistoryRow(
                order_id=order.pk,
                number=order.number,
                status=order.status,
                device_id=device_obj.pk,
                device_label=label,
                accepted_at=order.accepted_at,
                closed_at=order.closed_at,
                site_id=site.pk if site is not None else None,
                site_name=site.name if site is not None else None,
            )
        )
    return rows


def client_consignment_statement(
    *,
    client: Client,
    period: ReportPeriod | None = None,
    warehouse: Warehouse | None = None,
) -> warehouse_selectors.ClientConsignmentReport:
    """Ведомость израсходованных давальческих — обёртка над warehouse.selectors."""
    bounds = as_aware_bounds(period) if period is not None else (None, None)
    return warehouse_selectors.client_consignment_report(
        client=client,
        period=bounds,
        warehouse=warehouse,
    )
