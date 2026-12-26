import { formatQuantity } from "@/shared/quantity";
import Decimal from "decimal.js";
import type { PurchaseItemWrite, PurchaseWrite } from "@/api/types";

export type HeaderFormValues = {
  supplier: number;
  date?: string;
  document_number?: string;
  comment?: string;
};

export function purchasePayload(
  header: HeaderFormValues,
  items: PurchaseItemWrite[],
): PurchaseWrite {
  return {
    supplier: header.supplier,
    date: header.date || undefined,
    document_number: header.document_number || "",
    comment: header.comment || "",
    items,
  };
}

export function purchaseEstimate(items: PurchaseItemWrite[]) {
  return items
    .reduce((sum, row) => sum.plus(new Decimal(row.quantity).times(row.unit_cost)), new Decimal(0))
    .toFixed(2, Decimal.ROUND_HALF_UP);
}

export function packLabel(quantity: string, size: string, unit: string) {
  return (
    new Decimal(quantity).div(size).toFixed() +
    " уп. × " +
    formatQuantity(size).replace(".", ",") +
    " " +
    unit
  );
}
