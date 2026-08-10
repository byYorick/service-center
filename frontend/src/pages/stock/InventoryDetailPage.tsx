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
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  useApplyInventory,
  useInventory,
  useInventoryLines,
  useUpdateInventoryLines,
} from "@/api/hooks/useInventories";
import { useLots } from "@/api/hooks/useLots";
import type { InventoryItem } from "@/api/types";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { INVENTORY_STATUS_LABELS } from "@/shared/labels";
import { formatQuantity } from "@/shared/quantity";

type AddLineValues = {
  lot: number;
  actual_quantity: string;
  owner?: number | null;
};

export function InventoryDetailPage() {
  const { id } = useParams();
  const inventoryId = id ? Number.parseInt(id, 10) : undefined;
  const validId = Number.isFinite(inventoryId) ? inventoryId : undefined;

  const inventoryQuery = useInventory(validId);
  const linesQuery = useInventoryLines(validId);
  const updateLines = useUpdateInventoryLines(validId ?? 0);
  const applyInventory = useApplyInventory();

  const inventory = inventoryQuery.data;
  const isDraft = inventory?.status === "draft";

  const lotsQuery = useLots(
    inventory?.warehouse
      ? {
          warehouse: inventory.warehouse,
          page_size: 200,
          only_positive: false,
        }
      : undefined,
    Boolean(inventory?.warehouse),
  );

  const serverLines = useMemo(
    () => linesQuery.data?.results ?? inventory?.items ?? [],
    [linesQuery.data?.results, inventory?.items],
  );

  const [actualByLot, setActualByLot] = useState<Record<number, string>>({});
  const [addForm] = Form.useForm<AddLineValues>();

  useEffect(() => {
    const next: Record<number, string> = {};
    for (const line of serverLines) {
      next[line.lot] = line.actual_quantity;
    }
    setActualByLot(next);
  }, [serverLines]);

  const columns: ColumnsType<InventoryItem> = [
    { title: "Артикул", dataIndex: "part_article", key: "part_article" },
    { title: "Штрихкод", dataIndex: "lot_barcode", key: "lot_barcode" },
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
            value={actualByLot[row.lot] ?? row.actual_quantity}
            onChange={(e) => setActualByLot((prev) => ({ ...prev, [row.lot]: e.target.value }))}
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
        const actual = actualByLot[row.lot] ?? row.actual_quantity;
        try {
          return formatQuantity(
            new Decimal(actual || "0").minus(row.expected_quantity || "0").toFixed(),
          );
        } catch {
          return v;
        }
      },
    },
  ];

  const buildPayload = (extra?: AddLineValues) => {
    const byLot = new Map(
      serverLines.map((line) => [
        line.lot,
        {
          lot: line.lot,
          owner: line.owner,
          actual_quantity: actualByLot[line.lot] ?? line.actual_quantity,
        },
      ]),
    );
    if (extra) {
      byLot.set(extra.lot, {
        lot: extra.lot,
        owner: extra.owner ?? null,
        actual_quantity: extra.actual_quantity,
      });
    }
    return [...byLot.values()];
  };

  const saveLines = async (extra?: AddLineValues) => {
    if (!validId) {
      return;
    }
    try {
      await updateLines.mutateAsync(buildPayload(extra));
      notification.success({ message: "Строки сохранены" });
      if (extra) {
        addForm.resetFields();
      }
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось сохранить строки"),
      });
      throw error;
    }
  };

  const onApply = async () => {
    if (!validId) {
      return;
    }
    try {
      if (serverLines.length > 0) {
        await saveLines();
      }
      await applyInventory.mutateAsync(validId);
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

        {isDraft ? (
          <Space>
            <Button
              onClick={() => {
                void saveLines();
              }}
              loading={updateLines.isPending}
              disabled={serverLines.length === 0}
            >
              Сохранить факт
            </Button>
            <Popconfirm
              title="Провести инвентаризацию?"
              description="Будут созданы корректирующие движения. Документ станет неизменяемым."
              onConfirm={onApply}
              okText="Провести"
              cancelText="Отмена"
            >
              <Button type="primary" loading={applyInventory.isPending}>
                Провести
              </Button>
            </Popconfirm>
          </Space>
        ) : null}

        <Table<InventoryItem>
          rowKey="id"
          size="middle"
          loading={linesQuery.isFetching}
          columns={columns}
          dataSource={serverLines}
          pagination={false}
          locale={{ emptyText: "Нет строк — добавьте партию ниже" }}
        />

        {isDraft ? (
          <Form
            form={addForm}
            layout="inline"
            onFinish={async (values) => {
              try {
                await saveLines(values);
              } catch {
                /* notification already shown */
              }
            }}
          >
            <Form.Item
              name="lot"
              rules={[{ required: true, message: "Партия" }]}
              style={{ minWidth: 280 }}
            >
              <Select
                showSearch
                optionFilterProp="label"
                placeholder="Партия"
                loading={lotsQuery.isFetching}
                options={(lotsQuery.data?.results ?? []).map((lot) => ({
                  value: lot.id,
                  label:
                    `${lot.barcode || `#${lot.id}`} — ${lot.part_article ?? ""} ${lot.part_name ?? ""}`.trim(),
                }))}
              />
            </Form.Item>
            <Form.Item name="owner">
              <EntitySelect entity="client" placeholder="Владелец (сервис)" />
            </Form.Item>
            <Form.Item name="actual_quantity" rules={[{ required: true, message: "Факт" }]}>
              <Input placeholder="Факт" style={{ width: 120 }} />
            </Form.Item>
            <Form.Item>
              <Button type="dashed" htmlType="submit" loading={updateLines.isPending}>
                Добавить строку
              </Button>
            </Form.Item>
          </Form>
        ) : null}
      </Space>
    </Spin>
  );
}
