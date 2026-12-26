import { Form, type FormInstance } from "antd";
import { useLayoutEffect, useRef, useState } from "react";
import {
  draftLifetime,
  removeDraft,
  saveDraft,
  serializeForm,
  type OrderFormValues,
} from "@/shared/intakeDraft";

export function useIntakeDraft(
  form: FormInstance<OrderFormValues>,
  user: number,
  initial: OrderFormValues,
  restored: boolean,
) {
  // useWatch видит и setFieldsValue, включая ещё не раскрытые поля Form.List.
  const values = Form.useWatch([], { form, preserve: true }) as OrderFormValues | undefined;
  const serialized = values?.items?.length ? serializeForm(values) : undefined;
  const baseline = useRef(restored ? null : serializeForm(initial));
  const finished = useRef(false);
  const [status, setStatus] = useState<"empty" | "saved" | "failed" | "expired">("empty");
  useLayoutEffect(() => {
    if (finished.current || !serialized) return;
    if (serialized === baseline.current) {
      removeDraft();
      setStatus("empty");
      return;
    }
    const saved = saveDraft(user, serialized);
    setStatus(saved ? "saved" : "failed");
    if (!saved) return;
    const timeout = window.setTimeout(() => {
      if (!finished.current) {
        removeDraft();
        setStatus("expired");
      }
    }, draftLifetime);
    return () => window.clearTimeout(timeout);
  }, [user, serialized]);

  function finish() {
    finished.current = true;
    removeDraft();
  }
  return { status, finish };
}
