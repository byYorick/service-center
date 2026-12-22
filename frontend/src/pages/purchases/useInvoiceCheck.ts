import { Form, type FormInstance } from "antd";
import { useEffect, useState } from "react";
import { usePurchases } from "@/api/hooks/usePurchases";
import { useAuth } from "@/auth/useAuth";
import { PERM_VIEW_PURCHASE } from "@/shared/permissions";
import type { HeaderFormValues } from "./purchaseForms";

export function useInvoiceCheck(
  form: FormInstance<HeaderFormValues>,
  supplier?: number,
  excludeId?: number,
) {
  const { hasPermission } = useAuth();
  const number = Form.useWatch("document_number", form)?.trim() ?? "";
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(number), 300);
    return () => window.clearTimeout(timer);
  }, [number]);
  const active = Boolean(supplier && number && hasPermission(PERM_VIEW_PURCHASE));
  const ready = active && number === settled;
  const query = usePurchases(
    { supplier, document_number: settled, exclude_id: excludeId, page_size: 3 },
    ready,
  );
  return {
    checking: active && (!ready || query.isLoading),
    failed: ready && query.isError,
    matches: ready ? (query.data?.results ?? []) : [],
    count: ready ? (query.data?.count ?? 0) : 0,
  };
}
