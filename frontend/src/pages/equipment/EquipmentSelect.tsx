import { Select } from "antd";
import { useState } from "react";
import {
  useEquipmentList,
  useEquipmentOption,
  type EquipmentLists,
} from "@/api/hooks/useEquipment";
import type { ListQueryParams } from "@/api/listParams";

function labelOf(row: EquipmentLists[keyof EquipmentLists]) {
  if ("manufacturer" in row) return `${row.manufacturer} ${row.name}`;
  if ("pcb_code" in row)
    return [row.pcb_code, row.version, row.functional_block].filter(Boolean).join(" · ");
  if ("description" in row) return `${row.code} · ${row.description}`;
  return "name" in row ? `${row.code} · ${row.name}` : `${row.code} · ${row.equipment_model_name}`;
}

export function EquipmentSelect({
  id,
  path,
  value,
  onChange,
  disabled,
  filters,
  selectedLabel,
  placeholder,
}: {
  id?: string;
  path: keyof EquipmentLists;
  value?: number | null;
  onChange?: (value: number | null) => void;
  disabled?: boolean;
  filters?: ListQueryParams;
  selectedLabel?: string | null;
  placeholder?: string;
}) {
  const [search, setSearch] = useState("");
  const list = useEquipmentList(path, { ...filters, search }, !disabled);
  const options = (list.data?.results ?? []).map((row) => ({ value: row.id, label: labelOf(row) }));
  const needsOption = value != null && !options.some((row) => row.value === value);
  const selected = useEquipmentOption(path, needsOption && !selectedLabel ? value : undefined);
  const label = selectedLabel ?? (selected.data ? labelOf(selected.data) : null);
  if (needsOption && label) options.push({ value, label });
  return (
    <Select<number>
      id={id}
      value={value ?? undefined}
      onChange={(next) => onChange?.(next ?? null)}
      disabled={disabled}
      loading={list.isFetching}
      options={options}
      placeholder={placeholder ?? "Не указано"}
      allowClear
      showSearch
      onSearch={setSearch}
      filterOption={false}
      style={{ width: "100%" }}
    />
  );
}
