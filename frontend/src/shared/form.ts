import type { FormInstance } from "antd";
import { getApiFieldErrors } from "@/api/errors";

/** Раскладывает `fields` ответа API по полям формы (CS-31). */
export function applyApiFieldErrors(form: FormInstance, error: unknown): boolean {
  const fields = getApiFieldErrors(error);
  const entries = Object.entries(fields);
  if (entries.length === 0) {
    return false;
  }
  form.setFields(entries.map(([name, errors]) => ({ name, errors })));
  return true;
}
