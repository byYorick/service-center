import Decimal from "decimal.js";

import type { Requirement } from "@/api/hooks/useOrderRequirements";
import { formatQuantity } from "@/shared/quantity";

function positive(quantity: string | Decimal) {
  return new Decimal(quantity).greaterThan(0);
}

export function reservationTotal(need: Requirement, field: "reserved" | "issued" | "used") {
  return need.reservations.reduce((sum, row) => sum.plus(row[field]), new Decimal(0));
}

export function supplyStatus(need: Requirement) {
  if (need.cancelled_at) return "Отменена";
  const reserved = reservationTotal(need, "reserved");
  const issued = reservationTotal(need, "issued");
  if (!positive(need.outstanding) && issued.greaterThan(0)) return "Выдано, спишите в заказ";
  if (!positive(need.outstanding) && reserved.greaterThan(0)) return "В резерве";
  if (!positive(need.outstanding)) return "Списано";
  if (positive(need.shortage)) return `Не хватает ${formatQuantity(need.shortage)}`;
  if (positive(need.free_stock)) return "Можно взять со склада";
  if (positive(need.expected)) return "Ожидается поставка";
  return `Не обеспечено ${formatQuantity(need.outstanding)}`;
}

export function supplyTone(need: Requirement): "danger" | "warning" | "success" | "default" {
  if (need.cancelled_at) return "default";
  if (positive(need.shortage)) return "danger";
  if (positive(need.outstanding) || reservationTotal(need, "issued").greaterThan(0))
    return "warning";
  return "success";
}

export function stockStageLabel(needs: Requirement[]) {
  if (!needs.length) return "Нет потребностей";
  const shortage = needs.filter((need) => positive(need.shortage)).length;
  if (shortage) return `Не хватает · ${shortage} из ${needs.length}`;
  const outstanding = needs.filter((need) => positive(need.outstanding)).length;
  if (outstanding) return `Нужен резерв · ${outstanding} из ${needs.length}`;
  const issued = needs.filter((need) => reservationTotal(need, "issued").greaterThan(0)).length;
  if (issued) return `Выдано, не списано · ${issued} из ${needs.length}`;
  return "Обеспечено";
}
