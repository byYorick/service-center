import { Button, Card, Input, Radio, Select, Space, Typography } from "antd";
import Decimal from "decimal.js";
import { useMemo, useState } from "react";
import { useQueries } from "@tanstack/react-query";
import { apiClient } from "@/api/client";
import { keys } from "@/api/keys";
import type { components } from "@/api/generated/schema";
import { readStorageLocation, useStorageLocations } from "@/api/hooks/useStorageLocations";
import { useWarehouses } from "@/api/hooks/useWarehouses";
import type { PurchaseItemWrite } from "@/api/types";
import { useScanField } from "@/components/ScannerListener/useScanField";
import { notification } from "@/shared/feedback";
import { formatQuantity } from "@/shared/quantity";

type Placement = NonNullable<PurchaseItemWrite["placements"]>[number];
type Mode = "cell" | "item";
type History = { index: number; previous: Placement[] };

type Props = {
  items: PurchaseItemWrite[];
  labels: Record<number, string>;
  units: Record<number, string>;
  disabled?: boolean;
  onChange: (items: PurchaseItemWrite[]) => void;
};

const qty = (value: string) => new Decimal(value || "0");

function placedTotal(placements: Placement[] | undefined) {
  return (placements ?? []).reduce((sum, row) => sum.plus(row.quantity), new Decimal(0));
}

function remainingOf(item: PurchaseItemWrite) {
  return qty(item.quantity).minus(placedTotal(item.placements));
}

function withPlacement(
  item: PurchaseItemWrite,
  location: number,
  quantity: string,
): PurchaseItemWrite {
  const current = [...(item.placements ?? [])];
  const index = current.findIndex((row) => row.location === location);
  if (index >= 0) current[index] = { location, quantity };
  else current.push({ location, quantity });
  return { ...item, placements: current.filter((row) => qty(row.quantity).gt(0)) };
}

export function PurchasePlacementPanel({ items, labels, units, disabled, onChange }: Props) {
  const warehouses = useWarehouses({ kind: "service_main", is_active: true, page_size: 20 });
  const warehouse = warehouses.data?.results[0];
  const locations = useStorageLocations({
    warehouse: warehouse?.id,
    page_size: 200,
  });
  const cells = (locations.data?.results ?? []).filter(
    (row) => row.kind === "cell" || row.kind === "unplaced",
  );
  const partIds = useMemo(() => [...new Set(items.map((item) => item.part))], [items]);
  const cards = useQueries({
    queries: partIds.map((id) => ({
      queryKey: keys.parts.component(id, false),
      queryFn: async () =>
        (await apiClient.get<components["schemas"]["ComponentDetail"]>(`/parts/${id}/component/`))
          .data,
    })),
  });
  const suggested = useMemo(() => {
    const map = new Map<number, { id: number; code: string; name: string }[]>();
    partIds.forEach((id, index) => {
      const rows = (cards[index]?.data?.storage_locations ?? []).filter(
        (row) => row.kind === "cell" && (!warehouse || row.warehouse === warehouse.id),
      );
      map.set(
        id,
        rows.map((row) => ({ id: row.id, code: row.code, name: row.name })),
      );
    });
    return map;
  }, [cards, partIds, warehouse]);

  const [mode, setMode] = useState<Mode>("cell");
  const [current, setCurrent] = useState<number>();
  const [selected, setSelected] = useState(0);
  const [amount, setAmount] = useState("");
  const [lastAction, setLastAction] = useState("Размещение ещё не менялось.");
  const [history, setHistory] = useState<History[]>([]);
  const currentLocation = cells.find((row) => row.id === current);
  const line = items[selected];

  const remember = (index: number) => {
    setHistory((prev) => [...prev, { index, previous: [...(items[index].placements ?? [])] }]);
  };

  const applyToLine = (index: number, locationId: number, requested?: string) => {
    const item = items[index];
    if (!item) return;
    const already = (item.placements ?? []).find((row) => row.location === locationId);
    if (already && !requested) {
      setLastAction("Повторный скан адреса не увеличил количество.");
      return;
    }
    const left = remainingOf(item).plus(already ? already.quantity : 0);
    const nextQty = requested ? qty(requested) : left;
    if (nextQty.lte(0) || nextQty.gt(left)) {
      notification.warning({ message: "Количество размещения больше остатка позиции" });
      return;
    }
    remember(index);
    const next = items.map((row, i) =>
      i === index ? withPlacement(row, locationId, nextQty.toFixed(3)) : row,
    );
    onChange(next);
    const location = cells.find((row) => row.id === locationId);
    setLastAction(
      `${labels[item.part] ?? item.part}: ${formatQuantity(nextQty.toFixed(3))} → ${location?.code ?? locationId}`,
    );
    setAmount("");
  };

  const scanRef = useScanField("location", async ({ id }) => {
    const row = await readStorageLocation(id);
    if (warehouse && row.warehouse !== warehouse.id) {
      notification.warning({ message: "Адрес относится к другому складу" });
      return;
    }
    if (row.kind !== "cell" && row.kind !== "unplaced") {
      notification.warning({ message: "Для приёмки нужна ячейка или адрес «Без размещения»" });
      return;
    }
    if (mode === "cell") {
      if (current === row.id) {
        setLastAction("Повторный скан адреса не увеличил количество.");
        return;
      }
      setCurrent(row.id);
      setLastAction(`Текущий адрес: ${row.code}`);
      return;
    }
    applyToLine(selected, row.id);
  });

  const undo = () => {
    const last = history.at(-1);
    if (!last) return;
    onChange(
      items.map((row, i) => (i === last.index ? { ...row, placements: last.previous } : row)),
    );
    setHistory((prev) => prev.slice(0, -1));
    setLastAction("Последнее размещение отменено.");
  };

  if (!items.length) return null;

  return (
    <Card title="Размещение" size="small" className="purchase-placement">
      <div ref={scanRef} data-scan-target="lookup">
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Radio.Group
            value={mode}
            disabled={disabled}
            onChange={(event) => setMode(event.target.value)}
            options={[
              { value: "cell", label: "Ячейка → несколько позиций" },
              { value: "item", label: "Позиция → ячейка" },
            ]}
          />
          <div className="purchase-placement-current">
            <Typography.Text type="secondary">Текущий адрес</Typography.Text>
            <Typography.Title level={3} style={{ margin: 0 }}>
              {currentLocation ? `${currentLocation.code} — ${currentLocation.name}` : "Не выбран"}
            </Typography.Title>
          </div>
          <Typography.Text>{lastAction}</Typography.Text>
          <Space wrap>
            <Select
              aria-label="Адрес размещения"
              placeholder="Без размещения"
              allowClear
              disabled={disabled}
              value={current}
              onChange={(value) => {
                if (mode === "cell") {
                  if (value && value === current) {
                    setLastAction("Повторный выбор адреса не увеличил количество.");
                    return;
                  }
                  setCurrent(value);
                  return;
                }
                if (value) applyToLine(selected, value, amount || undefined);
              }}
              options={cells.map((row) => ({
                value: row.id,
                label: `${row.code} — ${row.name}`,
              }))}
              style={{ minWidth: 240 }}
            />
            <Select
              aria-label="Позиция размещения"
              value={selected}
              disabled={disabled}
              onChange={setSelected}
              options={items.map((item, index) => ({
                value: index,
                label: labels[item.part] ?? `Позиция ${index + 1}`,
              }))}
              style={{ minWidth: 240 }}
            />
            <Input
              aria-label="Количество размещения"
              placeholder="Остаток к размещению"
              value={amount}
              disabled={disabled}
              onChange={(event) => setAmount(event.target.value.replace(",", "."))}
              style={{ width: 180 }}
            />
            <Button
              disabled={disabled || current == null}
              onClick={() => current != null && applyToLine(selected, current, amount || undefined)}
            >
              Разместить
            </Button>
            <Button disabled={disabled || history.length === 0} onClick={undo}>
              Исправить последнее
            </Button>
          </Space>
          {line ? (
            <Typography.Text type="secondary">
              Остаток к размещению: {formatQuantity(remainingOf(line).toFixed(3))}{" "}
              {units[line.part] ?? ""}
            </Typography.Text>
          ) : null}
          <div className="purchase-placement-lines">
            {items.map((item, index) => {
              const hints = suggested.get(item.part) ?? [];
              return (
                <div key={`${item.part}-${index}`} className="purchase-placement-line">
                  <Typography.Text strong>
                    {labels[item.part] ?? `Позиция ${index + 1}`}
                  </Typography.Text>
                  <div>
                    Факт {formatQuantity(item.quantity)} · без размещения{" "}
                    {formatQuantity(remainingOf(item).toFixed(3))}
                  </div>
                  {hints.length === 1 ? (
                    <Typography.Text type="secondary">
                      В карточке указан адрес {hints[0].code}. Подтвердите фактическую ячейку.
                    </Typography.Text>
                  ) : hints.length > 1 ? (
                    <Typography.Text type="secondary">
                      В карточке несколько адресов: {hints.map((row) => row.code).join(", ")}.
                      Выберите фактическую ячейку.
                    </Typography.Text>
                  ) : (
                    <Typography.Text type="secondary">
                      Пустое размещение означает «Без размещения».
                    </Typography.Text>
                  )}
                  <ul>
                    {(item.placements ?? []).map((row) => {
                      const location = cells.find((cell) => cell.id === row.location);
                      return (
                        <li key={row.location}>
                          {location?.code ?? row.location}: {formatQuantity(row.quantity)}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              );
            })}
          </div>
        </Space>
      </div>
    </Card>
  );
}
