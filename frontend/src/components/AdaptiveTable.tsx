import { Table as AntTable, type TableProps } from "antd";
import { useLayoutEffect, useRef, useState } from "react";
import "./AdaptiveTable.css";

/** Учитываем ширину самой таблицы, в том числе в модальном окне или внутри строки. */
export function Table<T extends object | string>({ columns = [], ...props }: TableProps<T>) {
  const box = useRef<HTMLDivElement>(null);
  const [stacked, setStacked] = useState(false);
  const required = columns.reduce(
    (sum, col) => sum + (typeof col.width === "number" ? col.width : col.title ? 108 : 200),
    (props.rowSelection ? 40 : 0) + (props.expandable ? 44 : 0),
  );
  const threshold = columns.length < 2 ? required : Math.max(440, required);
  useLayoutEffect(() => {
    const node = box.current;
    if (!node) return;
    const measure = () => setStacked(node.clientWidth < threshold);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [threshold]);

  const fields: TableProps<T>["columns"] = columns.map((col) => ({
    ...col,
    fixed: undefined,
    ellipsis: false,
    width: stacked ? undefined : col.width,
    onCell: (record, index) => ({
      ...col.onCell?.(record, index),
      "data-label": typeof col.title === "string" ? col.title : undefined,
    }),
  }));
  return (
    <div ref={box} className="adaptive-table">
      <AntTable<T>
        {...props}
        columns={fields}
        tableLayout="fixed"
        className={[props.className, stacked && "stacked-table"].filter(Boolean).join(" ")}
      />
    </div>
  );
}
