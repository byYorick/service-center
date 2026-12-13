import { Descriptions, Space, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { Link } from "react-router-dom";
import type {
  BelowMinStockReport,
  PartsConsumptionReport,
  StaleLotsReport,
  StockBalancesReport,
} from "@/api/types";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";
import { warehouseKindLabel } from "./reportLabels";
export function StockBalancesBody({ data }: { data: StockBalancesReport }) {
  const columns: ColumnsType<StockBalancesReport["results"][number]> = [
    { title: "Склад", dataIndex: "warehouse_name" },
    {
      title: "Тип",
      dataIndex: "warehouse_kind",
      render: (v: string) => warehouseKindLabel(v),
    },
    {
      title: "Остаток сервиса",
      dataIndex: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Стоимость сервиса",
      dataIndex: "service_value",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Давальческие",
      dataIndex: "consignment_quantity",
      render: (v: string) => formatQuantity(v),
    },
  ];
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Descriptions column={2} size="small">
        <Descriptions.Item label="Стоимость запаса сервиса">
          <Typography.Text strong>{formatMoney(data.service_value_total)}</Typography.Text>
        </Descriptions.Item>
        <Descriptions.Item label="Давальческих всего">
          {formatQuantity(data.consignment_quantity_total)}
        </Descriptions.Item>
      </Descriptions>
      <Table
        scroll={{ x: "max-content" }}
        rowKey="warehouse_id"
        size="middle"
        pagination={false}
        columns={columns}
        dataSource={data.results}
        locale={{ emptyText: "Нет данных" }}
      />
    </Space>
  );
}

export function BelowMinStockBody({ data }: { data: BelowMinStockReport }) {
  const columns: ColumnsType<BelowMinStockReport["results"][number]> = [
    {
      title: "Артикул",
      dataIndex: "article",
      render: (v: string) => <Link to={`/parts?search=${encodeURIComponent(v)}`}>{v}</Link>,
    },
    { title: "Наименование", dataIndex: "name" },
    {
      title: "Физически",
      dataIndex: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Свободно",
      dataIndex: "available_quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "В резерве",
      dataIndex: "reserved_quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Минимум",
      dataIndex: "min_stock",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Не хватает свободных",
      dataIndex: "available_deficit",
      render: (v: string) => formatQuantity(v),
    },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="part_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Все позиции выше минимума" }}
    />
  );
}

export function StaleLotsBody({ data }: { data: StaleLotsReport }) {
  const columns: ColumnsType<StaleLotsReport["results"][number]> = [
    {
      title: "Партия",
      dataIndex: "lot_id",
      render: (v: number) => <Link to={`/stock/lots/${v}`}>{v}</Link>,
    },
    { title: "Артикул", dataIndex: "part_article" },
    { title: "Наименование", dataIndex: "part_name" },
    {
      title: "Кол-во",
      dataIndex: "quantity",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Себестоимость",
      dataIndex: "unit_cost",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Стоимость",
      dataIndex: "value",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Последнее движение",
      dataIndex: "last_movement_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    { title: "Дней простоя", dataIndex: "days_idle" },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="lot_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Залежавшихся партий нет" }}
    />
  );
}

export function PartsConsumptionBody({ data }: { data: PartsConsumptionReport }) {
  const columns: ColumnsType<PartsConsumptionReport["results"][number]> = [
    { title: "Артикул", dataIndex: "article" },
    { title: "Наименование", dataIndex: "name" },
    {
      title: "В ремонт",
      dataIndex: "repair_qty",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "В продажу",
      dataIndex: "sale_qty",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Всего",
      dataIndex: "total_qty",
      render: (v: string) => formatQuantity(v),
    },
  ];
  return (
    <Table
      scroll={{ x: "max-content" }}
      rowKey="part_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет расхода за период" }}
    />
  );
}
