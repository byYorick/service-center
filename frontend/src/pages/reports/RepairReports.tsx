import { BreakdownChart } from "./BreakdownChart";
import { Space, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { Link } from "react-router-dom";
import type {
  AvgRepairTimeReport,
  OrdersByStatusReport,
  OverdueOrdersReport,
  TechnicianOutputReport,
} from "@/api/types";
import { formatMoney } from "@/shared/money";
import { statusLabel, sharePercent } from "./reportLabels";
export function OrdersByStatusBody({
  data,
  from,
  to,
}: {
  data: OrdersByStatusReport;
  from?: string;
  to?: string;
}) {
  const columns: ColumnsType<OrdersByStatusReport["results"][number]> = [
    {
      title: "Статус",
      dataIndex: "status",
      render: (v: string) => (
        <Link
          to={
            "/orders?" +
            new URLSearchParams({
              status: v,
              ...(from ? { accepted_from: from + "T00:00:00" } : {}),
              ...(to ? { accepted_to: to + "T23:59:59.999999" } : {}),
            })
          }
        >
          {statusLabel(v)}
        </Link>
      ),
    },
    { title: "Заказов", dataIndex: "orders_count" },
    {
      title: "Работы",
      dataIndex: "works_total",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Запчасти",
      dataIndex: "parts_total",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Итого",
      dataIndex: "amount_total",
      render: (v: string) => formatMoney(v),
    },
  ];
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {data.results.length > 0 && (
        <BreakdownChart
          title="Сумма по статусам"
          items={data.results.map((row) => ({
            key: row.status,
            label: statusLabel(row.status),
            value: row.amount_total,
          }))}
        />
      )}
      <Table
        scroll={{ x: "max-content" }}
        rowKey="status"
        size="middle"
        pagination={false}
        columns={columns}
        dataSource={data.results}
        locale={{ emptyText: "Нет данных" }}
      />
    </Space>
  );
}

export function OverdueOrdersBody({ data }: { data: OverdueOrdersReport }) {
  const columns: ColumnsType<OverdueOrdersReport["results"][number]> = [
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
    {
      title: "Клиент",
      dataIndex: "client_name",
      render: (v: string, row) => <Link to={`/clients/${row.client_id}`}>{v}</Link>,
    },
    {
      title: "Обещано",
      dataIndex: "promised_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    { title: "Дней просрочки", dataIndex: "days_overdue" },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="order_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Просроченных заказов нет" }}
    />
  );
}

export function AvgRepairTimeBody({ data }: { data: AvgRepairTimeReport }) {
  const columns: ColumnsType<AvgRepairTimeReport["results"][number]> = [
    { title: "Тип оборудования", dataIndex: "device_kind" },
    { title: "Заказов", dataIndex: "orders_count" },
    { title: "Средний срок, дней", dataIndex: "avg_days" },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="device_kind"
      size="middle"
      pagination={false}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет данных" }}
    />
  );
}

export function TechnicianOutputBody({ data }: { data: TechnicianOutputReport }) {
  const columns: ColumnsType<TechnicianOutputReport["results"][number]> = [
    { title: "Мастер", dataIndex: "technician_name" },
    { title: "Заказов", dataIndex: "orders_count" },
    {
      title: "Сумма работ",
      dataIndex: "works_total",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Доля",
      dataIndex: "revenue_share",
      render: (v: string) => sharePercent(v),
    },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="technician_id"
      size="middle"
      pagination={false}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет данных" }}
    />
  );
}
