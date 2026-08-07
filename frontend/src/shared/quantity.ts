import Decimal from "decimal.js";

/** Форматирование количества (decimal-строка), без Number()/float. */
export function formatQuantity(value: string): string {
  try {
    const amount = new Decimal(value || "0");
    return amount.toFixed();
  } catch {
    return value;
  }
}
