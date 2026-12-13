import Decimal from "decimal.js";
import { ORDER_STATUS_LABELS, WAREHOUSE_KIND_LABELS } from "@/shared/labels";

export function statusLabel(status: string): string {
  return ORDER_STATUS_LABELS[status as keyof typeof ORDER_STATUS_LABELS] ?? status;
}

export function warehouseKindLabel(kind: string): string {
  return WAREHOUSE_KIND_LABELS[kind as keyof typeof WAREHOUSE_KIND_LABELS] ?? kind;
}

export function sharePercent(share: string): string {
  try {
    return `${new Decimal(share).mul(100).toFixed(1)} %`;
  } catch {
    return share;
  }
}
