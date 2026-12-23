import { decimalInput, quantityRules } from "../stock/stockInput";
import { Button, Form, Input, Modal, Select, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { PlusOutlined } from "@ant-design/icons";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useClientReceipts } from "@/api/hooks/useClientReceipts";
import {
  useClientStock,
  useClientStockMovements,
  useReturnClientStock,
  useTakeForRepair,
} from "@/api/hooks/useClientStock";
import { useOrders } from "@/api/hooks/useOrders";
import { useClientWarehouses } from "@/api/hooks/useWarehouses";
import type {
  ClientReceiptListItem,
  ClientStockMovement,
  ClientStockRow,
  WarehouseKind,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { EntitySelect } from "@/components/EntitySelect";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { applyApiFieldErrors } from "@/shared/form";
import {
  CLIENT_RECEIPT_STATUS_LABELS,
  MOVEMENT_KIND_LABELS,
  WAREHOUSE_KIND_LABELS,
} from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { PERM_VIEW_COST, canManageClientStock, canTakeForRepair } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

type TakeFormValues = {
  order: number;
  quantity: string;
  from_warehouse?: number;
};

type ReturnFormValues = {
  warehouse: number;
  quantity: string;
  from_warehouse?: number;
};

const STOCK_FILTER_KEYS = ["warehouse"];
const MOVEMENT_FILTER_KEYS = ["warehouse", "date_from", "date_to"];

export function ClientStockPanel({ clientId }: { clientId: number }) {
  const { role, hasPermission } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canManage = canManageClientStock(role);
  const canTake = canTakeForRepair(role);

  const stockParams = useDataTableParams({ prefix: "cst", filterKeys: STOCK_FILTER_KEYS });
  const stockQuery = useClientStock(clientId, stockParams.apiParams);

  const movementsParams = useDataTableParams({
    prefix: "csm",
    filterKeys: MOVEMENT_FILTER_KEYS,
  });
  const movementsQuery = useClientStockMovements(clientId, movementsParams.apiParams);

  const receiptsParams = useDataTableParams({ prefix: "cr" });
  const receiptsQuery = useClientReceipts({
    ...receiptsParams.apiParams,
    client: clientId,
  });

  const warehousesQuery = useClientWarehouses(clientId, { page_size: 200, is_active: true });
  const [orderSearch, setOrderSearch] = useState("");
  const ordersQuery = useOrders(
    { client: clientId, status_group: "open", search: orderSearch, page_size: 50, ordering: "-id" },
    { enabled: canTake },
  );

  const takeForRepair = useTakeForRepair(clientId);
  const returnStock = useReturnClientStock(clientId);

  const [takeRow, setTakeRow] = useState<ClientStockRow | null>(null);
  const [returnRow, setReturnRow] = useState<ClientStockRow | null>(null);
  const [takeForm] = Form.useForm<TakeFormValues>();
  const [returnForm] = Form.useForm<ReturnFormValues>();

  const warehouseOptions = (warehousesQuery.data?.results ?? []).map((w) => ({
    value: w.id,
    label: w.name,
  }));

  const stockColumns: ColumnsType<ClientStockRow> = [
    {
      title: "Артикул",
      dataIndex: "part_article",
      key: "part_article",
      render: (v: string, row) => <Link to={`/stock/lots/${row.lot}`}>{v}</Link>,
    },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    {
      title: "Штрихкод",
      dataIndex: "barcode",
      key: "barcode",
      render: (v: string, row) => <Link to={`/stock/lots/${row.lot}`}>{v}</Link>,
    },
    {
      title: "Склад",
      dataIndex: "warehouse_name",
      key: "warehouse_name",
      render: (name: string, row) => (
        <Space direction="vertical" size={0}>
          <span>{name}</span>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {WAREHOUSE_KIND_LABELS[row.warehouse_kind as WarehouseKind] ?? row.warehouse_kind}
          </Typography.Text>
        </Space>
      ),
    },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Продажа",
      dataIndex: "is_sellable",
      key: "is_sellable",
      render: (v: boolean) => (v ? <Tag>Можно</Tag> : <Tag color="orange">Давальческая</Tag>),
    },
    ...(canViewCost
      ? [
          {
            title: "Себест.",
            dataIndex: "unit_cost",
            key: "unit_cost",
            render: (v: string | null) => (v != null ? formatMoney(v) : "—"),
          } satisfies ColumnsType<ClientStockRow>[number],
        ]
      : []),
    {
      title: "",
      key: "actions",
      render: (_, row) => (
        <Space>
          {canTake && row.warehouse_kind === "client" ? (
            <Button
              type="link"
              size="small"
              onClick={() => {
                setOrderSearch("");
                setTakeRow(row);
                takeForm.setFieldsValue({
                  quantity: row.quantity,
                  from_warehouse: row.warehouse,
                  order: undefined,
                });
              }}
            >
              В ремонт
            </Button>
          ) : null}
          {canManage && row.warehouse_kind === "consignment_zone" ? (
            <Button
              type="link"
              size="small"
              onClick={() => {
                setReturnRow(row);
                returnForm.setFieldsValue({
                  quantity: row.quantity,
                  from_warehouse: row.warehouse,
                  warehouse: undefined,
                });
              }}
            >
              Возврат
            </Button>
          ) : null}
        </Space>
      ),
    },
  ];

  const movementColumns: ColumnsType<ClientStockMovement> = [
    {
      title: "Когда",
      dataIndex: "created_at",
      key: "created_at",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Вид",
      dataIndex: "kind",
      key: "kind",
      render: (v: ClientStockMovement["kind"]) => MOVEMENT_KIND_LABELS[v] ?? v,
    },
    { title: "Артикул", dataIndex: "part_article", key: "part_article" },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    { title: "Документ", dataIndex: "document_ref", key: "document_ref", ellipsis: true },
  ];

  const receiptColumns: ColumnsType<ClientReceiptListItem> = [
    {
      title: "№",
      dataIndex: "id",
      key: "id",
      sorter: true,
      render: (v: number) => <Link to={`/clients/${clientId}/receipts/${v}`}>{v}</Link>,
    },
    {
      title: "Документ клиента",
      dataIndex: "document_number",
      key: "document_number",
      render: (v: string) => v || "—",
    },
    {
      title: "Дата",
      dataIndex: "date",
      key: "date",
      sorter: true,
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    { title: "Склад", dataIndex: "warehouse_name", key: "warehouse_name" },
    {
      title: "Статус",
      dataIndex: "status",
      key: "status",
      render: (v: ClientReceiptListItem["status"]) => (
        <Tag color={v === "posted" ? "success" : "processing"}>
          {CLIENT_RECEIPT_STATUS_LABELS[v] ?? v}
        </Tag>
      ),
    },
    { title: "Позиций", dataIndex: "items_count", key: "items_count" },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Text type="secondary">
          Остатки давальческих по складам клиента и в зоне сервиса (BR-08…BR-12). Несколько позиций
          — одним приходом.
        </Typography.Text>
        <Space wrap>
          <Link to={`/clients/${clientId}/stock/reconciliation`}>Сверка остатков</Link>
          <PrintDocumentButton
            documentType="consignment_usage_report"
            objectId={clientId}
            label="Отчёт PDF"
            size="small"
          />
          {canManage ? (
            <Link to={`/clients/${clientId}/receipts/new`}>
              <Button type="primary" icon={<PlusOutlined />}>
                Оформить приход
              </Button>
            </Link>
          ) : null}
        </Space>
      </Space>

      <Typography.Title level={5} style={{ margin: 0 }}>
        Остатки
      </Typography.Title>
      <DataTable<ClientStockRow>
        rowKey={(row) => `${row.lot}-${row.warehouse}`}
        columns={stockColumns}
        dataSource={stockQuery.data?.results}
        loading={stockQuery.isFetching}
        error={stockQuery.error}
        total={stockQuery.data?.count}
        page={stockParams.params.page}
        pageSize={stockParams.params.pageSize}
        ordering={stockParams.params.ordering}
        onPageChange={stockParams.setPage}
        onOrderingChange={stockParams.setOrdering}
        emptyText="Нет давальческих остатков"
        emptyDescription="Оформите приход или дождитесь снятых деталей"
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Select
              allowClear
              placeholder="Склад"
              style={{ width: 240 }}
              value={
                stockParams.params.filters.warehouse
                  ? Number(stockParams.params.filters.warehouse)
                  : undefined
              }
              options={warehouseOptions}
              onChange={(v) => stockParams.setFilter("warehouse", v != null ? String(v) : null)}
            />
          </Space>
        }
      />

      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={5} style={{ margin: 0 }}>
          Приходы
        </Typography.Title>
        {canManage ? (
          <Link to={`/clients/${clientId}/receipts/new`}>
            <Button size="small" icon={<PlusOutlined />}>
              Новый приход (таблица)
            </Button>
          </Link>
        ) : null}
      </Space>
      <DataTable<ClientReceiptListItem>
        rowKey="id"
        columns={receiptColumns}
        dataSource={receiptsQuery.data?.results}
        loading={receiptsQuery.isFetching}
        error={receiptsQuery.error}
        total={receiptsQuery.data?.count}
        page={receiptsParams.params.page}
        pageSize={receiptsParams.params.pageSize}
        ordering={receiptsParams.params.ordering}
        onPageChange={receiptsParams.setPage}
        onOrderingChange={receiptsParams.setOrdering}
        emptyText="Приходов нет"
      />

      <Typography.Title level={5} style={{ margin: 0 }}>
        Движения
      </Typography.Title>
      <DataTable<ClientStockMovement>
        rowKey="id"
        columns={movementColumns}
        dataSource={movementsQuery.data?.results}
        loading={movementsQuery.isFetching}
        error={movementsQuery.error}
        total={movementsQuery.data?.count}
        page={movementsParams.params.page}
        pageSize={movementsParams.params.pageSize}
        ordering={movementsParams.params.ordering}
        onPageChange={movementsParams.setPage}
        onOrderingChange={movementsParams.setOrdering}
        emptyText="Движений нет"
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Select
              allowClear
              placeholder="Склад"
              style={{ width: 200 }}
              value={
                movementsParams.params.filters.warehouse
                  ? Number(movementsParams.params.filters.warehouse)
                  : undefined
              }
              options={warehouseOptions}
              onChange={(v) => movementsParams.setFilter("warehouse", v != null ? String(v) : null)}
            />
            <Input
              type="datetime-local"
              style={{ width: 220 }}
              value={movementsParams.params.filters.date_from ?? ""}
              onChange={(e) => movementsParams.setFilter("date_from", e.target.value || null)}
              placeholder="С"
            />
            <Input
              type="datetime-local"
              style={{ width: 220 }}
              value={movementsParams.params.filters.date_to ?? ""}
              onChange={(e) => movementsParams.setFilter("date_to", e.target.value || null)}
              placeholder="По"
            />
          </Space>
        }
      />

      <Modal
        title="Забрать в ремонт"
        open={Boolean(takeRow)}
        onCancel={() => setTakeRow(null)}
        onOk={() => takeForm.submit()}
        confirmLoading={takeForRepair.isPending}
        destroyOnHidden
        okText="Забрать"
        cancelText="Отмена"
      >
        {takeRow ? (
          <Typography.Paragraph type="secondary">
            {takeRow.part_article} · {takeRow.part_name} · партия {takeRow.barcode} · Остаток{" "}
            {formatQuantity(takeRow.quantity)}
          </Typography.Paragraph>
        ) : null}
        <Form<TakeFormValues>
          form={takeForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!takeRow) {
              return;
            }
            try {
              await takeForRepair.mutateAsync({
                lot: takeRow.lot,
                quantity: values.quantity,
                order: values.order,
                from_warehouse: values.from_warehouse ?? takeRow.warehouse,
              });
              notification.success({ message: "Деталь забрана в зону давальческих" });
              setTakeRow(null);
              takeForm.resetFields();
            } catch (error) {
              if (!applyApiFieldErrors(takeForm, error)) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось забрать в ремонт"),
                });
              }
            }
          }}
        >
          <Form.Item
            name="order"
            label="Заказ клиента"
            rules={[{ required: true, message: "Выберите заказ" }]}
          >
            <Select
              showSearch
              filterOption={false}
              onSearch={setOrderSearch}
              loading={ordersQuery.isFetching}
              notFoundContent="Нет открытых заказов по запросу"
              options={(ordersQuery.data?.results ?? []).map((o) => ({
                value: o.id,
                label: `${o.number} · ${o.device_label || "без устройства"}`,
              }))}
              placeholder="Заказ"
            />
          </Form.Item>
          <Form.Item
            name="quantity"
            label="Количество"
            normalize={decimalInput}
            rules={quantityRules}
          >
            <Input inputMode="decimal" />
          </Form.Item>
          <Form.Item name="from_warehouse" label="Со склада" hidden>
            <Input />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="Возврат на склад клиента"
        open={Boolean(returnRow)}
        onCancel={() => setReturnRow(null)}
        onOk={() => returnForm.submit()}
        confirmLoading={returnStock.isPending}
        destroyOnHidden
        okText="Вернуть"
        cancelText="Отмена"
      >
        {returnRow ? (
          <Typography.Paragraph type="secondary">
            {returnRow.part_article} · {returnRow.part_name} · партия {returnRow.barcode} · Остаток{" "}
            {formatQuantity(returnRow.quantity)}
          </Typography.Paragraph>
        ) : null}
        <Form<ReturnFormValues>
          form={returnForm}
          layout="vertical"
          onFinish={async (values) => {
            if (!returnRow) {
              return;
            }
            try {
              await returnStock.mutateAsync({
                lot: returnRow.lot,
                quantity: values.quantity,
                warehouse: values.warehouse,
                from_warehouse: values.from_warehouse ?? returnRow.warehouse,
              });
              notification.success({ message: "Возврат выполнен" });
              setReturnRow(null);
              returnForm.resetFields();
            } catch (error) {
              if (!applyApiFieldErrors(returnForm, error)) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось вернуть"),
                });
              }
            }
          }}
        >
          <Form.Item
            name="warehouse"
            label="Склад клиента"
            rules={[{ required: true, message: "Укажите склад" }]}
          >
            <EntitySelect
              entity="warehouse"
              params={{ client: clientId, kind: "client" }}
              placeholder="Склад клиента"
            />
          </Form.Item>
          <Form.Item
            name="quantity"
            label="Количество"
            normalize={decimalInput}
            rules={quantityRules}
          >
            <Input inputMode="decimal" />
          </Form.Item>
          <Form.Item name="from_warehouse" hidden>
            <Input />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
