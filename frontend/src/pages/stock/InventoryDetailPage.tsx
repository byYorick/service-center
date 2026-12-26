import { countPattern, decimalInput } from "./stockInput";
import { useScanField } from "@/components/ScannerListener/useScanField";
import { useLotLocations } from "@/api/hooks/useStorageLocations";
import { routeId } from "@/shared/routeId";
import {
  Alert,
  Button,
  Form,
  Input,
  Popconfirm,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import Decimal from "decimal.js";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useApplyInventory,
  useInventory,
  useUpdateInventoryLines,
} from "@/api/hooks/useInventories";
import { useLots } from "@/api/hooks/useLots";
import type { InventoryItem } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { INVENTORY_STATUS_LABELS } from "@/shared/labels";
import { formatQuantity } from "@/shared/quantity";
import { StorageLocationSelect } from "./StorageLocationSelect";

type AddLineValues = {
  lot: number;
  actual_quantity: string;
  owner?: number | null;
  location?: number | null;
  recount?: boolean;
};

export function InventoryDetailPage() {
  const { id } = useParams();
  const validId = routeId(id);

  return <InventoryEditor key={validId} validId={validId} />;
}
function InventoryEditor({ validId }: { validId?: number }) {
  const inventoryQuery = useInventory(validId);
  const [baseRevision, setBaseRevision] = useState<string>();
  const revision = baseRevision ?? inventoryQuery.data?.updated_at;
  const startEditing = () =>
    setBaseRevision((previous) => previous ?? inventoryQuery.data?.updated_at);

  const [search, setSearch] = useState("");
  const updateLines = useUpdateInventoryLines(validId ?? 0);
  const applyInventory = useApplyInventory();

  const inventory = inventoryQuery.data;
  const isDraft = inventory?.status === "draft";

  const lotsQuery = useLots(
    inventory?.warehouse
      ? {
          warehouse: inventory.warehouse,
          page_size: 50,
          search,
          only_positive: false,
        }
      : undefined,
    Boolean(inventory?.warehouse && isDraft),
  );

  const serverLines = useMemo(() => inventory?.items ?? [], [inventory?.items]);

  const [actualByLine, setActualByLine] = useState<Record<number, string>>({});
  const [addForm] = Form.useForm<AddLineValues>();

  const selectedLot = Form.useWatch("lot", addForm);
  const placements = useLotLocations(selectedLot);
  const places =
    placements.data?.filter(
      (p) => p.warehouse_id === inventory?.warehouse && p.location_kind !== "repair",
    ) ?? [];
  const scanRef = useScanField(
    "lot",
    ({ id, barcode }) => {
      startEditing();
      setSearch(barcode);
      addForm.setFieldsValue({ lot: id, location: undefined, owner: null });
    },
    isDraft,
  );
  const [savedMessage, setSavedMessage] = useState("");
  const [onlyDiff, setOnlyDiff] = useState(false);
  const busy = updateLines.isPending || applyInventory.isPending;
  const differences = serverLines.filter((row) => {
    const value = actualByLine[row.id] ?? row.actual_quantity;
    return !countPattern.test(value) || !new Decimal(value).eq(row.expected_quantity);
  });

  const pendingFact = Form.useWatch("actual_quantity", addForm);
  const incomplete = Boolean(selectedLot || pendingFact);
  const columns: ColumnsType<InventoryItem> = [
    { title: "Артикул", dataIndex: "part_article", key: "part_article" },
    {
      title: "Штрихкод",
      dataIndex: "lot_barcode",
      render: (value: string, row) => <Link to={`/stock/lots/${row.lot}`}>{value}</Link>,
    },
    {
      title: "Адрес",
      dataIndex: "location_code",
      key: "location_code",
      render: (code: string, row) => <Link to={`/stock/locations/${row.location}`}>{code}</Link>,
    },
    {
      title: "Владелец",
      dataIndex: "owner",
      key: "owner",
      render: (v: number | null) => (v == null ? "Сервис" : `#${v}`),
    },
    {
      title: "Учёт",
      dataIndex: "expected_quantity",
      key: "expected_quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Факт",
      dataIndex: "actual_quantity",
      key: "actual_quantity",
      render: (_: string, row) =>
        isDraft ? (
          <Input
            disabled={busy}
            inputMode="decimal"
            aria-label={`Факт ${row.lot_barcode} ${row.location_code}`}
            status={
              countPattern.test(actualByLine[row.id] ?? row.actual_quantity) ? undefined : "error"
            }
            value={actualByLine[row.id] ?? row.actual_quantity}
            onChange={(e) => {
              startEditing();
              setActualByLine((prev) => ({ ...prev, [row.id]: decimalInput(e.target.value) }));
            }}
            style={{ width: 120 }}
          />
        ) : (
          formatQuantity(row.actual_quantity)
        ),
    },
    {
      title: "Расхождение",
      dataIndex: "difference",
      key: "difference",
      render: (v: string, row) => {
        if (!isDraft) {
          return formatQuantity(v);
        }
        const actual = actualByLine[row.id] ?? row.actual_quantity;
        if (!countPattern.test(actual)) return "Проверьте факт";
        try {
          return formatQuantity(
            new Decimal(actual || "0").minus(row.expected_quantity || "0").toFixed(),
          );
        } catch {
          return v;
        }
      },
    },
    ...(isDraft
      ? [
          {
            title: "",
            key: "recount",
            render: (_: unknown, row: InventoryItem) => (
              <Popconfirm
                title="Обновить учётный остаток после пересчёта?"
                onConfirm={() =>
                  saveLines({
                    lot: row.lot,
                    owner: row.owner,
                    location: row.location,
                    recount: true,
                    actual_quantity: actualByLine[row.id] ?? row.actual_quantity,
                  })
                }
                okText="Подтвердить"
                cancelText="Отмена"
              >
                <Button type="link" loading={updateLines.isPending}>
                  Пересчитать
                </Button>
              </Popconfirm>
            ),
          },
        ]
      : []),
  ];

  const buildPayload = (extra?: AddLineValues) => {
    if (extra) return [{ ...extra, recount: extra.recount ?? false }];
    return serverLines.flatMap((line) => {
      const actual = actualByLine[line.id] ?? line.actual_quantity;
      return actual === line.actual_quantity
        ? []
        : [
            {
              lot: line.lot,
              owner: line.owner,
              location: line.location,
              recount: false,
              actual_quantity: actual,
            },
          ];
    });
  };

  const saveLines = async (extra?: AddLineValues) => {
    if (!validId || !revision) return false;
    try {
      const payload = buildPayload(extra);
      if (payload.length === 0) {
        setActualByLine({});
        return revision;
      }
      if (payload.some((line) => !countPattern.test(line.actual_quantity)))
        throw new Error("Укажите фактическое количество от нуля, до трёх знаков после запятой");
      const saved = await updateLines.mutateAsync({ lines: payload, revision });
      const nextRevision = saved[0].revision;
      setBaseRevision(nextRevision);
      setActualByLine((previous) => {
        const remaining = { ...previous };
        if (!extra) return {};
        for (const row of saved) delete remaining[row.id];
        return remaining;
      });
      setSavedMessage(extra?.recount ? "Пересчёт сохранён" : "Факт сохранён");
      if (extra && !extra.recount) {
        setSearch("");
        addForm.resetFields();
      }
      return nextRevision;
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось сохранить строки"),
      });
      return false;
    }
  };

  const onApply = async () => {
    if (!validId) {
      return;
    }
    try {
      const savedRevision = await saveLines();
      if (!savedRevision) return;
      await applyInventory.mutateAsync({ id: validId, revision: savedRevision });
      notification.success({ message: "Инвентаризация проведена" });
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось провести"),
      });
    }
  };

  if (inventoryQuery.isError) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(inventoryQuery.error, "Не удалось загрузить")}
      />
    );
  }

  return (
    <Spin spinning={inventoryQuery.isLoading}>
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
          <Typography.Title level={3} style={{ margin: 0 }}>
            Инвентаризация #{validId}
          </Typography.Title>
          <Space wrap>
            {inventory?.status === "posted" && validId ? (
              <PrintDocumentButton
                documentType="client_stock_reconciliation"
                objectId={validId}
                label="Акт сверки PDF"
              />
            ) : null}
            <Link to="/stock/inventories">← К списку</Link>
          </Space>
        </Space>

        {inventory ? (
          <Space wrap>
            <Tag color={inventory.status === "posted" ? "success" : "processing"}>
              {INVENTORY_STATUS_LABELS[inventory.status]}
            </Tag>
            <Typography.Text>Склад: {inventory.warehouse_name}</Typography.Text>
            <Typography.Text>Дата: {dayjs(inventory.date).format("DD.MM.YYYY")}</Typography.Text>
            {inventory.comment ? (
              <Typography.Text type="secondary">{inventory.comment}</Typography.Text>
            ) : null}
          </Space>
        ) : null}

        {isDraft && baseRevision && inventory?.updated_at !== baseRevision && !busy && (
          <Alert
            type="warning"
            message="Опись изменена в другом окне. Сверьте свои записи и обновите страницу перед повторным вводом."
          />
        )}
        {isDraft ? (
          <Space wrap>
            <Button
              onClick={() => {
                void saveLines();
              }}
              loading={updateLines.isPending}
              disabled={busy || serverLines.length === 0}
            >
              Сохранить факт
            </Button>
            <Popconfirm
              title="Провести инвентаризацию?"
              description={`Всего строк — ${serverLines.length}, расхождений — ${differences.length}. Будут проведены все строки. После этого документ нельзя изменить.`}
              onConfirm={onApply}
              okText="Провести"
              cancelText="Отмена"
            >
              <Button
                disabled={busy || incomplete || !serverLines.length}
                type="primary"
                loading={applyInventory.isPending}
              >
                Провести
              </Button>
            </Popconfirm>
          </Space>
        ) : null}

        <Space wrap>
          <Typography.Text>
            Строк {serverLines.length} · Расхождений {differences.length}
          </Typography.Text>
          {isDraft && (
            <Typography.Text role="status" type="secondary">
              {Object.keys(actualByLine).length ? "Есть несохранённые изменения" : savedMessage}
            </Typography.Text>
          )}
          <Button type={onlyDiff ? "primary" : "default"} onClick={() => setOnlyDiff(!onlyDiff)}>
            {onlyDiff ? "Показать все" : "Только расхождения"}
          </Button>
        </Space>
        {isDraft && incomplete && (
          <Alert
            type="info"
            message="Добавьте начатую строку или очистите поля перед проведением."
          />
        )}
        <Table<InventoryItem>
          rowKey="id"
          size="middle"
          loading={inventoryQuery.isFetching}
          scroll={{ x: 940 }}
          columns={columns}
          dataSource={onlyDiff ? differences : serverLines}
          pagination={{ defaultPageSize: 25, hideOnSinglePage: true }}
          locale={{ emptyText: onlyDiff ? "Расхождений нет" : "Нет строк — добавьте партию ниже" }}
        />

        {isDraft ? (
          <Form
            form={addForm}
            onValuesChange={startEditing}
            layout="vertical"
            disabled={busy}
            style={{ maxWidth: 620 }}
            onFinish={async (values) => {
              if (
                serverLines.some(
                  (row) =>
                    row.lot === values.lot &&
                    (row.owner ?? null) === (values.owner ?? null) &&
                    (values.location
                      ? row.location === values.location
                      : row.location_code === "UNPLACED"),
                )
              ) {
                notification.warning({ message: "Строка уже есть. Измените факт в таблице." });
                return;
              }
              await saveLines(values);
            }}
          >
            <div ref={scanRef} data-scan-target="lookup" data-scan-kind="lot">
              <Form.Item label="Партия" name="lot" rules={[{ required: true, message: "Партия" }]}>
                <Select
                  showSearch
                  allowClear
                  filterOption={false}
                  onSearch={setSearch}
                  onChange={(lot) => {
                    if (!lot) setSearch("");
                    addForm.setFieldsValue({ location: undefined, owner: null });
                  }}
                  placeholder="Партия"
                  loading={lotsQuery.isFetching}
                  options={(lotsQuery.data?.results ?? []).map((lot) => ({
                    value: lot.id,
                    label:
                      `${lot.barcode || `#${lot.id}`} — ${lot.part_article ?? ""} ${lot.part_name ?? ""}`.trim(),
                  }))}
                />
              </Form.Item>
            </div>
            {places.length > 0 && (
              <Form.Item label="По учёту · выберите размещение для заполнения адреса и владельца">
                <Space wrap>
                  {places.map((place) => (
                    <Button
                      key={`${place.location_id}-${place.owner_id}`}
                      style={{ height: "auto", whiteSpace: "normal" }}
                      onClick={() =>
                        addForm.setFieldsValue({
                          location: place.location_id,
                          owner: place.owner_id,
                        })
                      }
                    >
                      {place.location_code} · {place.owner_name ?? "Сервис"} ·{" "}
                      {formatQuantity(place.quantity)}
                    </Button>
                  ))}
                </Space>
              </Form.Item>
            )}
            <Form.Item name="owner" label="Владелец">
              <EntitySelect entity="client" placeholder="Владелец (сервис)" />
            </Form.Item>
            <Form.Item name="location" label="Адрес">
              <StorageLocationSelect warehouse={inventory?.warehouse} />
            </Form.Item>
            <Form.Item
              name="actual_quantity"
              normalize={decimalInput}
              label="Факт"
              rules={[
                { required: true, message: "Укажите факт" },
                {
                  pattern: countPattern,
                  message: "Введите число от нуля, до трёх знаков после запятой",
                },
              ]}
            >
              <Input inputMode="decimal" placeholder="Факт" style={{ width: 120 }} />
            </Form.Item>
            <Form.Item>
              <Button type="dashed" htmlType="submit" loading={updateLines.isPending}>
                Добавить строку
              </Button>
              <Button
                onClick={() => {
                  addForm.resetFields();
                  setSearch("");
                }}
              >
                Очистить
              </Button>
            </Form.Item>
          </Form>
        ) : null}
      </Space>
    </Spin>
  );
}
