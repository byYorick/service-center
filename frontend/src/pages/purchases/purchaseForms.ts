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
