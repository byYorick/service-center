import { Input, Space } from "antd";
import type { DataTableParams } from "./useDataTableParams";

type Props = {
  filters: DataTableParams["filters"];
  setFilter: (key: string, value: string | null) => void;
};

export function DateRangeFilter({ filters, setFilter }: Props) {
  return (
    <Space wrap>
      {(["date_from", "date_to"] as const).map((key) => {
        const label = key === "date_from" ? "Дата с" : "Дата по";
        return (
          <Input
            key={key}
            type="date"
            style={{ width: 160 }}
            min={key === "date_to" ? filters.date_from : undefined}
            max={key === "date_from" ? filters.date_to : undefined}
            value={filters[key] ?? ""}
            onChange={(e) => {
              if (e.target.validity.valid) setFilter(key, e.target.value || null);
            }}
            aria-label={label}
            title={label}
          />
        );
      })}
    </Space>
  );
}
