import { Select } from "antd";
import { useState } from "react";
import {
  readStorageLocation,
  useStorageLocation,
  useStorageLocations,
  type StorageLocation,
} from "@/api/hooks/useStorageLocations";
import { useScanField } from "@/components/ScannerListener/useScanField";
import { notification } from "@/shared/feedback";
import { LOCATION_STORAGE_KINDS } from "./storageLocationLabels";

type Props = {
  warehouse?: number;
  value?: number;
  onChange?: (value?: number) => void;
  id?: string;
  label?: string;
  exclude?: number;
  allowedKinds?: StorageLocation["kind"][];
  placeholder?: string;
};

export function StorageLocationSelect({
  warehouse,
  value,
  onChange,
  id,
  label,
  exclude,
  allowedKinds = LOCATION_STORAGE_KINDS,
  placeholder = "Без размещения",
}: Props) {
  const [search, setSearch] = useState("");
  const list = useStorageLocations({ warehouse, search, page_size: 200 });
  const selected = useStorageLocation(value);
  const found = list.data?.results ?? [];
  const locations =
    selected.data && !found.some((item) => item.id === selected.data?.id)
      ? [...found, selected.data]
      : found;
  const options = locations
    .filter(
      (item) =>
        item.id !== exclude &&
        allowedKinds.includes(item.kind) &&
        (!warehouse || item.warehouse === warehouse),
    )
    .map((item) => ({
      value: item.id,
      label: `${item.warehouse_name} / ${item.code} — ${item.name}`,
    }));

  const scanRef = useScanField("location", async ({ id: locationId }) => {
    const row = await readStorageLocation(locationId);
    if (
      (warehouse && row.warehouse !== warehouse) ||
      row.id === exclude ||
      !allowedKinds.includes(row.kind)
    ) {
      notification.warning({ message: "Адрес не подходит для операции" });
      return;
    }
    setSearch("");
    onChange?.(row.id);
  });

  return (
    <div ref={scanRef} data-scan-target="lookup" data-scan-kind="location">
      <Select<number>
        id={id}
        aria-label={label}
        value={value}
        onChange={onChange}
        showSearch
        onSearch={setSearch}
        filterOption={false}
        allowClear
        placeholder={placeholder}
        loading={list.isFetching}
        options={options}
        style={{ width: "100%", minWidth: 200 }}
      />
    </div>
  );
}
