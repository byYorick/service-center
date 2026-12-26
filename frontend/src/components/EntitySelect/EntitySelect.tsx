import { getApiErrorDetail } from "@/api/errors";
import { Select, Spin } from "antd";
import { useMemo, useState } from "react";
import {
  useEntitySearch,
  type EntityOption,
  type EntitySearchKind,
} from "@/api/hooks/useEntitySearch";

type EntitySelectProps = {
  id?: string;
  ariaLabel?: string;
  autoFocus?: boolean;
  entity: EntitySearchKind;
  value?: number | null;
  onChange?: (value: number | null, option?: EntityOption) => void;
  placeholder?: string;
  allowClear?: boolean;
  disabled?: boolean;
  /** Доп. фильтры API (например client для складов). */
  params?: Record<string, string | number | boolean | undefined>;
  /** Опции вне текущего поиска (например только что созданная сущность). */
  extraOptions?: EntityOption[];
};

/**
 * Async-поиск сущности для форм (клиент, номенклатура, склад).
 */
export function EntitySelect({
  id,
  ariaLabel,
  autoFocus,
  entity,
  value,
  onChange,
  placeholder,
  allowClear = true,
  disabled,
  params,
  extraOptions,
}: EntitySelectProps) {
  const [search, setSearch] = useState("");
  const query = useEntitySearch(entity, search, params);
  const options = useMemo(() => {
    const fromSearch = query.data ?? [];
    if (!extraOptions?.length) {
      return fromSearch;
    }
    const seen = new Set(fromSearch.map((option) => option.value));
    return [...extraOptions.filter((option) => !seen.has(option.value)), ...fromSearch];
  }, [extraOptions, query.data]);

  const defaultPlaceholder =
    entity === "client"
      ? "Клиент"
      : entity === "part"
        ? "Номенклатура"
        : entity === "supplier"
          ? "Поставщик"
          : entity === "order"
            ? "Заказ-наряд"
            : "Склад";

  return (
    <Select
      id={id}
      aria-label={ariaLabel}
      autoFocus={autoFocus}
      showSearch
      filterOption={false}
      allowClear={allowClear}
      disabled={disabled}
      placeholder={placeholder ?? defaultPlaceholder}
      value={value ?? undefined}
      options={options}
      onSearch={setSearch}
      onOpenChange={(open) => {
        if (!open) setSearch("");
      }}
      loading={query.isFetching}
      onChange={(next, option) =>
        onChange?.(next ?? null, Array.isArray(option) ? undefined : option)
      }
      notFoundContent={
        query.isFetching ? (
          <Spin size="small" />
        ) : query.isError ? (
          getApiErrorDetail(query.error)
        ) : (
          "Ничего не найдено"
        )
      }
      style={{ width: "100%" }}
    />
  );
}
