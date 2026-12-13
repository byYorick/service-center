import type { ParameterValue } from "@/api/hooks/useComponents";

export function valueLabel(value: ParameterValue) {
  const { definition, number, range_end, boolean, text } = value;
  if (number !== null) {
    return [number, range_end === null ? "" : `– ${range_end}`, definition.unit]
      .filter(Boolean)
      .join(" ");
  }
  if (boolean !== null) return boolean ? "Да" : "Нет";
  return text || "Неизвестно";
}
