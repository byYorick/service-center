import type { Request, RequestWrite } from "@/api/hooks/useProcurement";
import type { EntityOption } from "@/components/EntitySelect";
import Decimal from "decimal.js";

export type RequestSeed = {
  draft?: Request;
  supplier?: EntityOption;
  parts: EntityOption[];
  items: RequestWrite["items"];
  expected?: string;
};
export const normalize = (value: string) => value.trim().replace(",", ".");
export const quantityRule = {
  pattern: /^(?!0+(?:\.0+)?$)\d{1,9}(?:\.\d{1,3})?$/,
  message: "Больше нуля, до 3 знаков после запятой",
};
export const moneyRule = {
  pattern: /^\d{1,10}(?:\.\d{1,2})?$/,
  message: "До 2 знаков после запятой",
};
export function left(row: Request["items"][number]) {
  return new Decimal(row.quantity).minus(row.received).minus(row.drafted);
}
export function editSeed(draft: Request): RequestSeed {
  return {
    draft,
    supplier: { value: draft.supplier, label: draft.supplier_name },
    expected: draft.expected_on,
    parts: draft.items.map((row) => ({
      value: row.part,
      label: row.part_article + " · " + row.part_name,
    })),
    items: draft.items.map(({ part, quantity, requirement, offer }) => ({
      part,
      quantity,
      requirement,
      offer,
    })),
  };
}
