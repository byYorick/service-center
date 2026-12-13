import { Descriptions, Space, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { Link } from "react-router-dom";
import type {
  ClientConsignmentReport,
  ClientRepairHistoryReport,
  ClientStockReport,
} from "@/api/types";
import { formatQuantity } from "@/shared/quantity";
import { statusLabel, warehouseKindLabel } from "./reportLabels";
export function ClientStockBody({ data }: { data: ClientStockReport }) {
  const columns: ColumnsType<ClientStockReport["results"][number]> = [
    {
      title: "Партия",
      dataIndex: "lot",
      render: (v: number) => <Link to={`/stock/lots/${v}`}>{v}</Link>,
    },
    { title: "Склад", dataIndex: "warehouse_name" },
    {
      title: "Тип",
      dataIndex: "warehouse_kind",
      render: (v: string) => warehouseKindLabel(v),
    },
    { title: "Артикул", dataIndex: "part_article" },
    { title: "Наименование", dataIndex: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      render: (v: string) => formatQuantity(v),
    },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey={(row) => `${row.lot}-${row.warehouse_id}`}
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Остатков нет" }}
    />
  );
}

export function ClientRepairHistoryBody({ data }: { data: ClientRepairHistoryReport }) {
  const columns: ColumnsType<ClientRepairHistoryReport["results"][number]> = [
    {
      title: "Номер",
      dataIndex: "number",
      render: (v: string, row) => <Link to={`/orders/${row.order_id}`}>{v}</Link>,
    },
    {
      title: "Статус",
      dataIndex: "status",
      render: (v: string) => statusLabel(v),
    },
    { title: "Оборудование", dataIndex: "device_label" },
    {
      title: "Принят",
      dataIndex: "accepted_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Закрыт",
      dataIndex: "closed_at",
      render: (v: string | null) => (v ? dayjs(v).format("DD.MM.YYYY HH:mm") : "—"),
    },
    {
      title: "Объект",
      dataIndex: "site_name",
      render: (v: string | null) => v ?? "—",
    },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="order_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Заказов нет" }}
    />
  );
}

export function ClientConsignmentBody({ data }: { data: ClientConsignmentReport }) {
  const columns: ColumnsType<ClientConsignmentReport["lines"][number]> = [
    { title: "Артикул", dataIndex: "part_article" },
    { title: "Наименование", dataIndex: "part_name" },
    {
      title: "Нач. остаток",
      dataIndex: "opening",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Приход",
      dataIndex: "receipts",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "В ремонт",
      dataIndex: "taken_for_repair",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "В заказы",
      dataIndex: "issued_to_orders",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Возврат",
      dataIndex: "returned",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Кон. остаток",
      dataIndex: "closing",
      render: (v: string) => formatQuantity(v),
    },
  ];
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Descriptions column={2} size="small">
        <Descriptions.Item label="Начальный остаток">
          {formatQuantity(data.opening_balance)}
        </Descriptions.Item>
        <Descriptions.Item label="Приход">{formatQuantity(data.receipts)}</Descriptions.Item>
        <Descriptions.Item label="В ремонт">
          {formatQuantity(data.taken_for_repair)}
        </Descriptions.Item>
        <Descriptions.Item label="В заказы">
          {formatQuantity(data.issued_to_orders)}
        </Descriptions.Item>
        <Descriptions.Item label="Возврат">{formatQuantity(data.returned)}</Descriptions.Item>
        <Descriptions.Item label="Конечный остаток">
          <Typography.Text strong>{formatQuantity(data.closing_balance)}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Table
        scroll={{ x: "max-content" }}
        rowKey="lot"
        size="middle"
        pagination={{ pageSize: 50 }}
        columns={columns}
        dataSource={data.lines}
        locale={{ emptyText: "Нет строк" }}
      />
    </Space>
  );
}
