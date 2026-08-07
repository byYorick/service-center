import Decimal from "decimal.js";

/** Форматирование денежной строки без Number()/float (CS-28). */
export function formatMoney(value: string): string {
  try {
    const amount = new Decimal(value || "0").toFixed(2);
    const [intPart, frac] = amount.split(".");
    const grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");
    return `${grouped},${frac}\u00a0₽`;
  } catch {
    return value;
  }
}

/** Проверка долга/суммы с сервера без пересчёта (CS-13). */
export function isPositiveMoney(value: string | null | undefined): boolean {
  try {
    return new Decimal(value || "0").greaterThan(0);
  } catch {
    return false;
  }
}
