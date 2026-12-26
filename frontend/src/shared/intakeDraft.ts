import dayjs, { type Dayjs } from "dayjs";
import type { OrderUrgency } from "@/api/types";

export type Terms = {
  technician?: number | null;
  promised_at?: Dayjs | null;
  estimate?: string | null;
};

export type IntakeItem = {
  custom?: boolean;
  terms?: Terms;
  device?: number;
  device_location?: number | null;
  defect_declared?: string;
  completeness?: string;
  appearance?: string;
};

export type OrderFormValues = Terms & {
  client?: number;
  urgency: OrderUrgency;
  printLabels?: boolean;
  items: IntakeItem[];
};

const key = "intake-draft";
const version = 1;
export const draftLifetime = 8 * 60 * 60 * 1000;

function terms({ technician, promised_at, estimate }: Terms) {
  return {
    technician: technician ?? null,
    promised_at: promised_at?.toISOString() ?? null,
    estimate: estimate ?? null,
  };
}

// Явный список полей исключает контакты, опции поиска и формы диалогов.
export function serializeForm(values: OrderFormValues) {
  return JSON.stringify({
    client: values.client ?? null,
    urgency: values.urgency,
    printLabels: values.printLabels === true,
    ...terms(values),
    items: values.items.map((row) => ({
      device: row.device ?? null,
      device_location: row.device_location ?? null,
      defect_declared: row.defect_declared ?? "",
      completeness: row.completeness ?? "",
      appearance: row.appearance ?? "",
      ...(row.custom ? { custom: true, terms: terms(row.terms ?? {}) } : {}),
    })),
  });
}

function check(valid: unknown): asserts valid {
  if (!valid) throw new Error("Повреждён черновик приёмки");
}

function record(value: unknown): asserts value is Record<string, unknown> {
  check(value && typeof value === "object" && !Array.isArray(value));
}

function id(value: unknown) {
  if (value === null) return null;
  check(typeof value === "number" && Number.isSafeInteger(value) && value > 0);
  return value;
}

function readTerms(value: unknown): Terms {
  record(value);
  const { estimate, promised_at } = value;
  check(estimate === null || typeof estimate === "string");
  check(
    promised_at === null ||
      (typeof promised_at === "string" &&
        dayjs(promised_at).isValid() &&
        dayjs(promised_at).toISOString() === promised_at),
  );
  return {
    estimate,
    technician: id(value.technician),
    promised_at: promised_at === null ? null : dayjs(promised_at),
  };
}

function readItem(value: unknown): IntakeItem {
  record(value);
  const { custom, defect_declared, completeness, appearance } = value;
  check(custom === undefined || custom === true);
  check(
    typeof defect_declared === "string" &&
      typeof completeness === "string" &&
      typeof appearance === "string",
  );
  return {
    device: id(value.device) ?? undefined,
    device_location: id(value.device_location),
    defect_declared,
    completeness,
    appearance,
    ...(custom ? { custom, terms: readTerms(value.terms) } : {}),
  };
}

export function removeDraft() {
  try {
    sessionStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}

export function saveDraft(user: number, serialized: string) {
  try {
    sessionStorage.setItem(
      key,
      JSON.stringify({ version, user, time: Date.now(), form: JSON.parse(serialized) }),
    );
    return true;
  } catch {
    // При переполнении не предлагать устаревшие условия как актуальные.
    removeDraft();
    return false;
  }
}

export function readDraft(user: number): {
  values?: OrderFormValues;
  time?: number;
  warning?: string;
} {
  let raw;
  try {
    raw = sessionStorage.getItem(key);
  } catch {
    return { warning: "Хранилище недоступно. Черновик не сохранится." };
  }
  if (raw === null) return {};
  try {
    const data: unknown = JSON.parse(raw);
    record(data);
    if (data.user !== user) {
      removeDraft();
      return {};
    }
    const { time, form } = data;
    check(
      data.version === version &&
        typeof time === "number" &&
        Number.isSafeInteger(time) &&
        time <= Date.now(),
    );
    if (Date.now() - time >= draftLifetime) {
      removeDraft();
      return {};
    }
    record(form);
    const { urgency, items } = form;
    check(urgency === "normal" || urgency === "urgent");
    check(Array.isArray(items) && items.length);
    return {
      time,
      values: {
        client: id(form.client) ?? undefined,
        printLabels: form.printLabels === true,
        urgency,
        items: items.map(readItem),
        ...readTerms(form),
      },
    };
  } catch {
    removeDraft();
    return { warning: "Черновик повреждён. Проверьте заказы клиента перед повторной приёмкой." };
  }
}
