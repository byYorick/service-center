import Decimal from "decimal.js";
import type { SaleItem, SaleReturnBrief } from "@/api/types";

export function normalizeDecimal(value: string): string {
  return value.trim().replace(",", ".");
}

export function isPositiveQuantity(value: string): boolean {
  try {
    return /^\d{1,9}(\.\d{1,3})?$/.test(value) && new Decimal(value).greaterThan(0);
  } catch {
    return false;
  }
}

export function remainingReturnQty(item: SaleItem, returns: SaleReturnBrief[]): string {
  let returned = new Decimal(0);
  for (const saleReturn of returns) {
    for (const row of saleReturn.items) {
      if (row.sale_item === item.id) {
        try {
          returned = returned.plus(row.quantity);
        } catch {
          // ignore
        }
      }
    }
  }
  try {
    return new Decimal(item.quantity).minus(returned).toFixed();
  } catch {
    return item.quantity;
  }
}
