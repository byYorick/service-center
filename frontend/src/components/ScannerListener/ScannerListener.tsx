import { notification } from "@/shared/feedback";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useScanLookup } from "@/api/hooks/useScan";
import { SCAN_FIELD_EVENT } from "./useScanField";

/** Макс. интервал между символами сканера, мс (docs/06-frontend-conventions.md). */
const SCAN_INTERVAL_MS = 50;
/** Минимальная длина буфера — отсекает случайный Enter после одного символа. */
const MIN_CODE_LENGTH = 4;

/**
 * Глобальный слушатель сканера (клавиатура + Enter в конце кода).
 * Быстрый ввод → буфер; при Enter — в поле с data-scan-target или переход по GET /scan/{code}.
 */
export function ScannerListener() {
  const navigate = useNavigate();
  const { mutateAsync: lookupScan } = useScanLookup();
  const bufferRef = useRef("");
  const lastKeyAtRef = useRef(0);
  const busyRef = useRef(false);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) {
        bufferRef.current = "";
        return;
      }
      if (event.isComposing) {
        return;
      }

      const now = performance.now();

      if (event.key === "Enter") {
        const code = bufferRef.current;
        const completedAt = lastKeyAtRef.current;
        bufferRef.current = "";
        lastKeyAtRef.current = 0;
        if (
          code.length < MIN_CODE_LENGTH ||
          now - completedAt > SCAN_INTERVAL_MS * 2 ||
          busyRef.current
        ) {
          return;
        }

        const target = event.target;
        const scoped =
          target instanceof Element ? target.closest('[data-scan-target="lookup"]') : null;
        if (scoped) {
          event.preventDefault();
          event.stopImmediatePropagation();
          scoped.dispatchEvent(new CustomEvent(SCAN_FIELD_EVENT, { detail: code }));
          return;
        }
        // Поле уже приняло символы и обработает Enter само. При паузе сканера
        // в глобальном буфере может остаться только конец штрихкода.
        if (
          target instanceof Element &&
          target.closest("input,textarea,select,[contenteditable=true],form,[role=dialog]")
        ) {
          return;
        }
        if (
          Array.from(document.querySelectorAll('[role="dialog"]')).some(
            (dialog) => dialog.getClientRects().length,
          )
        )
          return;
        event.preventDefault();
        busyRef.current = true;
        void lookupScan(code)
          .then((result) => {
            if (result.url) {
              navigate(result.url);
            }
          })
          .catch((error: unknown) => {
            notification.error({
              message: getApiErrorDetail(error, "Неизвестный штрихкод"),
            });
          })
          .finally(() => {
            busyRef.current = false;
          });
        return;
      }

      if (!/^[0-9]$/.test(event.key)) {
        bufferRef.current = "";
        return;
      }

      if (bufferRef.current.length > 0 && now - lastKeyAtRef.current > SCAN_INTERVAL_MS) {
        bufferRef.current = event.key;
      } else {
        bufferRef.current += event.key;
      }
      lastKeyAtRef.current = now;
    };

    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [lookupScan, navigate]);

  return null;
}
