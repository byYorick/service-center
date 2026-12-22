import type {
  ParameterDefinition,
  ParameterValue,
  ParameterValueWrite,
} from "@/api/hooks/useComponents";
export type Entry = { raw: string; end?: string; unit?: string };
export type Specs = Record<string, Entry>;

export function initialSpecs(values: ParameterValue[]): Specs {
  return Object.fromEntries(
    values.map((v) => [
      v.definition.code,
      {
        raw: v.number ?? (v.boolean == null ? v.text : v.boolean ? "Да" : "Нет"),
        end: v.range_end ?? "",
        unit: v.definition.unit,
      },
    ]),
  );
}

export function parameterChanges(
  fields: ParameterDefinition[],
  specs: Specs,
  existing: ParameterValue[],
): ParameterValueWrite[] {
  const changes: ParameterValueWrite[] = [];
  const original = initialSpecs(existing);
  for (const d of fields) {
    const code = d.code;
    const item = specs[code];
    if (!item || JSON.stringify(original[code]) === JSON.stringify(item)) continue;
    const text = item.raw.trim();
    if (!text && !item.end?.trim()) {
      if (original[code]) changes.push({ code, remove: true });
      continue;
    }
    const old = existing.find((v) => v.definition.code === code);
    const entry: ParameterValueWrite = {
      code,
      source: old?.source,
      conditions: old?.conditions,
      confidence: old?.confidence,
    };
    if (d.kind === "number" || d.kind === "range") {
      const number = (value = "") => {
        const raw = value.trim().replace(",", ".");
        if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(raw))
          throw new Error("Проверьте число в поле «" + d.name + "»");
        return raw;
      };
      entry.number = number(text);
      if (d.kind === "range") entry.range_end = number(item.end);
      entry.unit = item.unit ?? d.unit;
    } else if (d.kind === "boolean") entry.boolean = text === "Да";
    else entry.text = text;
    changes.push(entry);
  }
  return changes;
}
