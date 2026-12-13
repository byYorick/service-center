import { Alert, Empty, Table } from "antd";
import type { ColumnsType, TablePaginationConfig, TableProps } from "antd/es/table";
import type { FilterValue, SorterResult } from "antd/es/table/interface";
import type { Key, ReactNode } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { withServerSort } from "./sort";

export type DataTableProps<T extends object> = {
  columns: ColumnsType<T>;
  scroll?: TableProps<T>["scroll"];
  dataSource: T[] | undefined;
  rowKey: keyof T | ((record: T) => Key);
  loading?: boolean;
  error?: unknown;
  total?: number;
  page: number;
  pageSize: number;
  ordering?: string;
  onPageChange: (page: number, pageSize: number) => void;
  onOrderingChange: (ordering?: string) => void;
  emptyText?: string;
  emptyDescription?: string;
  toolbar?: ReactNode;
  onRow?: TableProps<T>["onRow"];
  size?: TableProps<T>["size"];
  expandable?: TableProps<T>["expandable"];
  rowClassName?: TableProps<T>["rowClassName"];
  rowSelection?: TableProps<T>["rowSelection"];
};

function orderingFromSorter<T>(sorter: SorterResult<T> | SorterResult<T>[]): string | undefined {
  const single = Array.isArray(sorter) ? sorter[0] : sorter;
  if (!single || !single.order || !single.field) {
    return undefined;
  }
  const field = Array.isArray(single.field) ? single.field.join("__") : String(single.field);
  return single.order === "descend" ? `-${field}` : field;
}

/**
 * Единая таблица списков: серверная пагинация/сортировка, empty и error.
 * Фильтры и search живут в query-string через `useDataTableParams`.
 */
export function DataTable<T extends object>({
  columns,
  scroll = { x: "max-content" },
  dataSource,
  rowKey,
  loading,
  error,
  total = 0,
  page,
  pageSize,
  ordering,
  onPageChange,
  onOrderingChange,
  emptyText = "Нет данных",
  emptyDescription = "Измените фильтры или добавьте запись",
  toolbar,
  onRow,
  size = "middle",
  expandable,
  rowClassName,
  rowSelection,
}: DataTableProps<T>) {
  const sortedColumns = withServerSort(columns, ordering);

  const pagination: TablePaginationConfig = {
    current: page,
    pageSize,
    total,
    showSizeChanger: true,
    pageSizeOptions: ["10", "25", "50", "100"],
    showTotal: (count) => `Всего: ${count}`,
  };

  const handleChange: TableProps<T>["onChange"] = (
    nextPagination,
    _filters: Record<string, FilterValue | null>,
    sorter,
  ) => {
    const nextOrdering = orderingFromSorter(sorter);
    if (nextOrdering !== (ordering || undefined)) {
      onOrderingChange(nextOrdering);
    }

    const nextPage = nextPagination.current ?? 1;
    const nextSize = nextPagination.pageSize ?? pageSize;
    if (nextPage !== page || nextSize !== pageSize) {
      onPageChange(nextPage, nextSize);
    }
  };

  return (
    <>
      {toolbar}
      {error ? (
        <Alert
          type="error"
          showIcon
          message={getApiErrorDetail(error, "Не удалось загрузить список")}
        />
      ) : null}
      {!error || dataSource?.length ? (
        <Table<T>
          scroll={scroll}
          rowKey={rowKey as string | ((record: T) => Key)}
          columns={sortedColumns}
          dataSource={dataSource}
          loading={loading}
          pagination={pagination}
          onChange={handleChange}
          onRow={onRow}
          size={size}
          expandable={expandable}
          rowClassName={rowClassName}
          rowSelection={rowSelection}
          locale={{
            emptyText: (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={emptyText}>
                {emptyDescription}
              </Empty>
            ),
          }}
        />
      ) : null}
    </>
  );
}
