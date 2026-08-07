import type { ColumnsType } from "antd/es/table";

export function sorterOrder(
  ordering: string | undefined,
  field: string,
): "ascend" | "descend" | null {
  if (!ordering) {
    return null;
  }
  if (ordering === field) {
    return "ascend";
  }
  if (ordering === `-${field}`) {
    return "descend";
  }
  return null;
}

/** Колонки с серверной сортировкой: выставляет `sortOrder` из `ordering` в URL. */
export function withServerSort<T extends object>(
  columns: ColumnsType<T>,
  ordering: string | undefined,
): ColumnsType<T> {
  return columns.map((column) => {
    if (!("dataIndex" in column) || column.sorter !== true) {
      return column;
    }
    const dataIndex = column.dataIndex;
    const field = Array.isArray(dataIndex) ? dataIndex.join("__") : String(dataIndex);
    return {
      ...column,
      sortOrder: sorterOrder(ordering, field),
    };
  });
}
