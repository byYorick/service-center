import { notification } from "@/shared/feedback";
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useScanLookup } from "@/api/hooks/useScan";
import { SCAN_FIELD_EVENT } from "./useScanField";

/** Макс. интервал между символами сканера, мс (docs/06-frontend-conventions.md). */
const SCAN_INTERVAL_MS = 50;
/** Пауза после последнего символа до Enter: сканер может слать суффикс с задержкой. */
const SCAN_ENTER_GRACE_MS = 150;
/** Минимальная длина буфера — отсекает случайный Enter после одного символа. */
const MIN_CODE_LENGTH = 4;

function visibleDialogs(): Element[] {
  return Array.from(document.querySelectorAll('[role="dialog"]')).filter(
    (dialog) => dialog.getClientRects().length,
  );
}

function scanConsumer(target: EventTarget | null): Element | null {
  return target instanceof Element ? target.closest("[data-scan-target]") : null;
}

function dispatchScan(target: Element, code: string) {
  target.dispatchEvent(new CustomEvent(SCAN_FIELD_EVENT, { detail: code }));
}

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
          now - completedAt > SCAN_ENTER_GRACE_MS ||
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
          dispatchScan(scoped, code);
          return;
        }
        // Поля вроде подбора продажи принимают символы сами и обрабатывают Enter.
        if (
          scanConsumer(target) &&
          !(target instanceof Element && target.closest('[data-scan-target="lookup"]'))
        ) {
          return;
        }

        const dialogs = visibleDialogs();
        if (dialogs.length) {
          event.preventDefault();
          busyRef.current = true;
          void lookupScan(code)
            .then((result) => {
              const dialog = dialogs[dialogs.length - 1];
              const match = dialog.querySelector(
                `[data-scan-target="lookup"][data-scan-kind="${result.type}"]`,
              );
              if (match) {
                dispatchScan(match, code);
                return;
              }
              notification.warning({
                message: "Штрихкод не подходит к открытому окну. Закройте его или выберите поле.",
              });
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

        if (
          target instanceof Element &&
          target.closest("input,textarea,select,[contenteditable=true],form")
        ) {
          return;
        }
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

      const rapid = bufferRef.current.length > 0 && now - lastKeyAtRef.current <= SCAN_INTERVAL_MS;
      if (rapid && !scanConsumer(event.target)) {
        event.preventDefault();
        event.stopPropagation();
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
