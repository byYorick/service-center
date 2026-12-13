import { useEffect, useRef } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useScanLookup } from "@/api/hooks/useScan";
import type { ScanResult } from "@/api/types";
import { notification } from "@/shared/feedback";

export const SCAN_FIELD_EVENT = "scan-field-code";

export function useScanField(
  type: ScanResult["type"],
  select: (result: ScanResult) => void | Promise<void>,
  enabled = true,
) {
  const ref = useRef<HTMLDivElement>(null);
  const busy = useRef(false);
  const { mutateAsync } = useScanLookup();
  useEffect(() => {
    const field = ref.current;
    if (!field || !enabled) return;
    const receive = (event: Event) => {
      if (
        !(event instanceof CustomEvent) ||
        typeof event.detail !== "string" ||
        !event.detail.trim() ||
        busy.current
      )
        return;
      busy.current = true;
      void mutateAsync(event.detail)
        .then(async (result) => {
          if (!field.isConnected) return;
          if (result.type !== type) {
            notification.warning({ message: "Штрихкод не подходит для выбранного поля" });
            return;
          }
          await select(result);
        })
        .catch((error: unknown) => {
          notification.error({ message: getApiErrorDetail(error, "Неизвестный штрихкод") });
        })
        .finally(() => {
          busy.current = false;
        });
    };
    field.addEventListener(SCAN_FIELD_EVENT, receive);
    return () => field.removeEventListener(SCAN_FIELD_EVENT, receive);
  }, [enabled, mutateAsync, select, type]);
  return ref;
}
