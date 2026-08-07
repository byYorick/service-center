import Decimal from "decimal.js";
import { formatMoney } from "@/shared/money";

type BreakdownItem = {
  key: string;
  label: string;
  value: string;
};

type BreakdownChartProps = {
  items: BreakdownItem[];
  /** Подпись над колонками. */
  title?: string;
};

/**
 * Горизонтальные полосы доли — без chart-библиотеки.
 * Значения — денежные decimal-строки с сервера (CS-13).
 */
export function BreakdownChart({ items, title }: BreakdownChartProps) {
  let max = new Decimal(0);
  for (const item of items) {
    try {
      const abs = new Decimal(item.value || "0").abs();
      if (abs.greaterThan(max)) {
        max = abs;
      }
    } catch {
      /* ignore bad cell */
    }
  }
  if (max.isZero()) {
    max = new Decimal(1);
  }

  return (
    <div>
      {title ? <div style={{ marginBottom: 12, fontWeight: 500 }}>{title}</div> : null}
      <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
        {items.map((item) => {
          let widthPct = "0";
          try {
            widthPct = new Decimal(item.value || "0").abs().div(max).mul(100).toFixed(1);
          } catch {
            widthPct = "0";
          }
          const hasBar = widthPct !== "0.0" && widthPct !== "0";
          return (
            <div key={item.key}>
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 12,
                  marginBottom: 4,
                  fontSize: 13,
                }}
              >
                <span>{item.label}</span>
                <span>{formatMoney(item.value)}</span>
              </div>
              <div
                style={{
                  height: 10,
                  borderRadius: 4,
                  background: "rgba(0, 0, 0, 0.06)",
                  overflow: "hidden",
                }}
              >
                <div
                  style={{
                    width: `${widthPct}%`,
                    height: "100%",
                    borderRadius: 4,
                    background: "var(--ant-color-primary, #1677ff)",
                    minWidth: hasBar ? 4 : 0,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
