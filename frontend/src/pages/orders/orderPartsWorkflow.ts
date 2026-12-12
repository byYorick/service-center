import type { RepairOrder } from "@/api/types";

const ACTIVE_STATUSES = new Set([
  "accepted",
  "diagnostics",
  "approval",
  "awaiting_parts",
  "in_repair",
]);

export function hasActivePartsWorkflow(order: RepairOrder) {
  return !order.is_readonly && ACTIVE_STATUSES.has(order.status);
}
