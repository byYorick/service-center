import type { LotCondition } from "@/api/types";

export type HeaderFormValues = {
  supplier: number;
  date?: string;
  document_number?: string;
  comment?: string;
};

export type AddLineValues = {
  part: number;
  condition: LotCondition;
  quantity: string;
  unit_cost: string;
  sale_price?: string | null;
  reserved_for_order?: number | null;
};
