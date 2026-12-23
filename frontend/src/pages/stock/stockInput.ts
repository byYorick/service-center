import Decimal from "decimal.js";
import type { LotAllocation } from "@/components/LotPicker";

export function decimalInput(value: string) {
  return value.trim().replace(",", ".");
}

export const countPattern = /^\d{1,9}(?:\.\d{1,3})?$/;
export const quantityRules = [
  { required: true, message: "Укажите количество" },
  {
    validator: async (_: unknown, value: string) => {
      if (value && (!countPattern.test(value) || new Decimal(value).lte(0)))
        throw new Error("Введите количество больше нуля, до трёх знаков после запятой");
    },
  },
];

export function matchesQuantity(rows: LotAllocation[], quantity: string) {
  return (
    countPattern.test(quantity) &&
    rows.length > 0 &&
    rows.every((row) => countPattern.test(row.quantity)) &&
    rows.reduce((total, row) => total.plus(row.quantity), new Decimal(0)).eq(quantity)
  );
}
