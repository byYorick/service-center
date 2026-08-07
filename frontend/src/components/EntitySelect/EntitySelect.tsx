import { Select, Spin } from "antd";
import { useMemo, useState } from "react";
import { useEntitySearch, type EntitySearchKind } from "@/api/hooks/useEntitySearch";

type EntitySelectProps = {
  entity: EntitySearchKind;
  value?: number | null;
  onChange?: (value: number | null) => void;
  placeholder?: string;
  allowClear?: boolean;
  disabled?: boolean;
  /** Доп. фильтры API (например client для складов). */
  params?: Record<string, string | number | boolean | undefined>;
};

/**
 * Async-поиск сущности для форм (клиент, номенклатура, склад).
 */
export function EntitySelect({
  entity,
  value,
  onChange,
  placeholder,
  allowClear = true,
  disabled,
  params,
}: EntitySelectProps) {
  const [search, setSearch] = useState("");
  const query = useEntitySearch(entity, search, params);
  const options = useMemo(() => query.data ?? [], [query.data]);

  const defaultPlaceholder =
    entity === "client"
      ? "Клиент"
      : entity === "part"
        ? "Номенклатура"
        : entity === "supplier"
          ? "Поставщик"
          : "Склад";

  return (
    <Select
      showSearch
      filterOption={false}
      allowClear={allowClear}
      disabled={disabled}
      placeholder={placeholder ?? defaultPlaceholder}
      value={value ?? undefined}
      options={options}
      onSearch={setSearch}
      onChange={(next) => onChange?.(next ?? null)}
      notFoundContent={query.isFetching ? <Spin size="small" /> : "Ничего не найдено"}
      style={{ width: "100%" }}
    />
  );
}
