import { Alert, Input, Radio, Space, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import Decimal from "decimal.js";
import { useEffect, useMemo, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useLotPickPreview } from "@/api/hooks/useLots";
import { usePartLots } from "@/api/hooks/useStock";
import type { LotCondition, PartLot, PickPreviewAllocation } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { LOT_CONDITION_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { PERM_VIEW_COST } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { SCAN_FIELD_EVENT, useScanField } from "@/components/ScannerListener/useScanField";
import { notification } from "@/shared/feedback";

export type LotAllocation = {
  lot_id: number;
  barcode: string;
  condition: LotCondition;
  quantity: string;
  unit_cost?: string | null;
};

export type LotPickerProps = {
  /** Номенклатура, по которой подбираются партии. */
  partId: number | null;
  /** Склад списания / расхода. */
  warehouseId: number | null;
  /** Требуемое количество (decimal-строка). */
  quantity: string;
  locationId?: number;
  availableOnly?: boolean;
  /** Фильтр состояния для FIFO и списка. */
  condition?: LotCondition | null;
  /**
   * Владелец остатка: `null` — сервис, число — клиент,
   * `undefined` — без фильтра владельца.
   */
  ownerId?: number | null;
  /** Контролируемые выбранные аллокации. */
  value?: LotAllocation[];
  onChange?: (allocations: LotAllocation[]) => void;
  disabled?: boolean;
  /** Стартовый режим. */
  fixedMode?: boolean;
  defaultMode?: "fifo" | "manual";
};

type PickerMode = "fifo" | "manual";

function isPositiveQuantity(value: string): boolean {
  try {
    return new Decimal(value || "0").greaterThan(0);
  } catch {
    return false;
  }
}

function toAllocations(rows: PickPreviewAllocation[]): LotAllocation[] {
  return rows.map((row) => ({
    lot_id: row.lot_id,
    barcode: row.barcode,
    // OpenAPI отдаёт condition как string; значения — ConditionEnum.
    condition: row.condition as LotCondition,
    quantity: row.quantity,
    unit_cost: row.unit_cost,
  }));
}

/**
 * Универсальный выбор партий: FIFO-превью + ручной выбор.
 * Переиспользуется в списании (04), заказах (06) и продажах (09).
 */
export function LotPicker({
  partId,
  warehouseId,
  quantity,
  condition,
  ownerId,
  value,
  onChange,
  disabled,
  fixedMode = false,
  defaultMode = "fifo",
  locationId,
  availableOnly = true,
}: LotPickerProps) {
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const [mode, setMode] = useState<PickerMode>(defaultMode);
  const [manualQty, setManualQty] = useState<Record<number, string>>({});

  const lotsQuery = usePartLots(
    warehouseId ? (partId ?? undefined) : undefined,
    partId && warehouseId
      ? {
          warehouse: warehouseId,
          location: locationId,
          available_only: availableOnly,
          condition: condition ?? undefined,
          owner: ownerId === null ? "service" : ownerId !== undefined ? ownerId : undefined,
          only_positive: true,
          page_size: 200,
          ordering: "received_at",
        }
      : undefined,
    true,
  );

  const lots = useMemo(() => lotsQuery.data?.results ?? [], [lotsQuery.data?.results]);
  const scanRef = useScanField(
    "lot",
    ({ id }) => {
      const lot = lots.find((row) => row.id === id);
      if (!lot || !isPositiveQuantity(quantity) || new Decimal(quantity).gt(lot.balance)) {
        notification.warning({ message: "Партия или количество не подходят для выбранного среза" });
        return;
      }
      setManualQty({ [id]: quantity });
      setMode("manual");
    },
    !disabled && Boolean(partId && warehouseId),
  );
  const anchorLotId = lots[0]?.id;

  const previewQuery = useLotPickPreview(
    anchorLotId,
    warehouseId && isPositiveQuantity(quantity)
      ? {
          quantity,
          warehouse: warehouseId,
          location: locationId,
          available_only: availableOnly,
          condition: condition ?? undefined,
          owner: ownerId === undefined ? undefined : ownerId === null ? "service" : ownerId,
        }
      : undefined,
    mode === "fifo" && Boolean(anchorLotId),
  );

  const fifoAllocations = useMemo(
    () => (previewQuery.data ? toAllocations(previewQuery.data.allocations) : []),
    [previewQuery.data],
  );

  const controlled = value !== undefined;
  const fifoValue = controlled ? value : fifoAllocations;

  useEffect(() => {
    if (mode !== "fifo" || !onChange) {
      return;
    }
    const next =
      previewQuery.data && !previewQuery.isError
        ? toAllocations(previewQuery.data.allocations)
        : [];
    onChange(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- не зацикливать на onChange identity
  }, [mode, previewQuery.data, previewQuery.isError]);

  const manualAllocations = useMemo(() => {
    const rows: LotAllocation[] = [];
    for (const lot of lots) {
      const qty = manualQty[lot.id];
      if (!qty) continue;
      if (!isPositiveQuantity(qty) || new Decimal(qty).gt(lot.balance)) {
        return [];
      }
      rows.push({
        lot_id: lot.id,
        barcode: lot.barcode,
        condition: lot.condition,
        quantity: qty,
        unit_cost: lot.unit_cost,
      });
    }
    return rows;
  }, [lots, manualQty]);

  useEffect(() => {
    if (mode !== "manual" || !onChange) {
      return;
    }
    onChange(manualAllocations);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, manualAllocations]);

  const displayAllocations = mode === "fifo" ? fifoValue : controlled ? value : manualAllocations;

  const fifoColumns: ColumnsType<LotAllocation> = [
    { title: "Штрихкод", dataIndex: "barcode", key: "barcode" },
    {
      title: "Состояние",
      dataIndex: "condition",
      key: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Количество",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Себестоимость",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null | undefined) =>
              v != null && v !== "" ? formatMoney(v) : "—",
          } satisfies ColumnsType<LotAllocation>[number],
        ]
      : []),
  ];

  const manualColumns: ColumnsType<PartLot> = [
    { title: "Штрихкод", dataIndex: "barcode", key: "barcode" },
    {
      title: "Состояние",
      dataIndex: "condition",
      key: "condition",
      render: (v: LotCondition) => LOT_CONDITION_LABELS[v] ?? v,
    },
    {
      title: "Остаток",
      dataIndex: "balance",
      key: "balance",
      render: (v: string) => formatQuantity(v),
    },
    ...(canViewCost
      ? [
          {
            title: "Себестоимость",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<PartLot>[number],
        ]
      : []),
    {
      title: "Взять",
      key: "take",
      render: (_: unknown, lot: PartLot) => (
        <Input
          disabled={disabled}
          aria-label={`Взять из партии ${lot.barcode}`}
          inputMode="decimal"
          pattern={fixedMode ? "[0-9]{1,9}([.][0-9]{1,3})?" : undefined}
          title="Укажите количество с точностью до трёх знаков после запятой"
          status={
            manualQty[lot.id] &&
            (!isPositiveQuantity(manualQty[lot.id]) ||
              new Decimal(manualQty[lot.id]).gt(lot.balance))
              ? "error"
              : undefined
          }
          value={manualQty[lot.id] ?? ""}
          placeholder="0"
          onChange={(e) => {
            const next = e.target.value.replace(",", ".");
            setManualQty((prev) => ({ ...prev, [lot.id]: next }));
            if (controlled && onChange) {
              const merged = { ...manualQty, [lot.id]: next };
              const rows: LotAllocation[] = [];
              for (const item of lots) {
                const qty = merged[item.id];
                if (!qty || !isPositiveQuantity(qty)) {
                  continue;
                }
                rows.push({
                  lot_id: item.id,
                  barcode: item.barcode,
                  condition: item.condition,
                  quantity: qty,
                  unit_cost: item.unit_cost,
                });
              }
              onChange(rows);
            }
          }}
          style={{ width: 100 }}
        />
      ),
    },
  ];

  if (!partId || !warehouseId) {
    return (
      <Typography.Text type="secondary">
        Укажите номенклатуру и склад, чтобы подобрать партии
      </Typography.Text>
    );
  }

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      {lotsQuery.isError && (
        <Alert
          type="error"
          message={getApiErrorDetail(lotsQuery.error, "Не удалось загрузить партии")}
        />
      )}
      {(!fixedMode || mode === "manual") && (
        <div ref={scanRef} data-scan-target="lookup" data-scan-kind="lot">
          <Input.Search
            aria-label="Штрихкод партии"
            placeholder="Штрихкод партии"
            disabled={disabled || !partId || !warehouseId}
            onPressEnter={(event) => event.preventDefault()}
            onSearch={(code) =>
              scanRef.current?.dispatchEvent(
                new CustomEvent(SCAN_FIELD_EVENT, { detail: code.trim() }),
              )
            }
          />
        </div>
      )}
      {!fixedMode && (
        <Radio.Group
          disabled={disabled}
          value={mode}
          onChange={(e) => setMode(e.target.value as PickerMode)}
          optionType="button"
          buttonStyle="solid"
          options={[
            { value: "fifo", label: "FIFO" },
            { value: "manual", label: "Вручную" },
          ]}
        />
      )}

      {mode === "fifo" ? (
        <>
          {previewQuery.isError ? (
            <Alert
              type="error"
              showIcon
              message={getApiErrorDetail(previewQuery.error, "Не удалось получить FIFO")}
            />
          ) : null}
          {!isPositiveQuantity(quantity) ? (
            <Typography.Text type="secondary">Укажите количество больше нуля</Typography.Text>
          ) : (
            <Table<LotAllocation>
              size="small"
              scroll={{ x: "max-content" }}
              rowKey="lot_id"
              loading={previewQuery.isFetching || lotsQuery.isFetching}
              columns={fifoColumns}
              dataSource={displayAllocations}
              pagination={false}
              locale={{ emptyText: "Нет подходящих партий" }}
            />
          )}
        </>
      ) : (
        <Table<PartLot>
          size="small"
          scroll={{ x: "max-content" }}
          rowKey="id"
          loading={lotsQuery.isFetching}
          columns={manualColumns}
          dataSource={lots}
          pagination={{ pageSize: 20, showSizeChanger: false, hideOnSinglePage: true }}
          locale={{ emptyText: "Нет партий с остатком" }}
        />
      )}
    </Space>
  );
}
