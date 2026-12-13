import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  InputNumber,
  Row,
  Space,
  Spin,
  Switch,
  Table,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import Decimal from "decimal.js";
import { useMemo, useState } from "react";
import { Link, Navigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useDownloadReportXlsx, useReport, type ReportQueryParams } from "@/api/hooks/useReports";
import type {
  AvgRepairTimeReport,
  BelowMinStockReport,
  CashPeriodReport,
  ClientConsignmentReport,
  ClientRepairHistoryReport,
  ClientStockReport,
  GrossMarginReport,
  OrdersByStatusReport,
  OverdueOrdersReport,
  PartsConsumptionReport,
  PurchaseExpensesReport,
  RevenueReport,
  StaleLotsReport,
  StockBalancesReport,
  TechnicianOutputReport,
} from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { ORDER_STATUS_LABELS, WAREHOUSE_KIND_LABELS } from "@/shared/labels";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";
import { BreakdownChart } from "./BreakdownChart";
import { getReportMeta, MARGIN_DIRECTION_LABELS, VIEW_COST_PERM } from "./reportMeta";

type FilterForm = {
  date_from?: string;
  date_to?: string;
  client?: number | null;
  warehouse?: number | null;
  days?: number;
  overdue?: boolean;
};

function todayIso(): string {
  return dayjs().format("YYYY-MM-DD");
}

function monthStartIso(): string {
  return dayjs().startOf("month").format("YYYY-MM-DD");
}

function statusLabel(status: string): string {
  return ORDER_STATUS_LABELS[status as keyof typeof ORDER_STATUS_LABELS] ?? status;
}

function warehouseKindLabel(kind: string): string {
  return WAREHOUSE_KIND_LABELS[kind as keyof typeof WAREHOUSE_KIND_LABELS] ?? kind;
}

function sharePercent(share: string): string {
  try {
    return `${new Decimal(share).mul(100).toFixed(1)} %`;
  } catch {
    return share;
  }
}

/**
 * Универсальный просмотрщик отчёта: период, таблица/сводка, Excel.
 * Себестоимость скрыта без view_cost (BR-39); сервер — источник правды.
 */
export function ReportViewPage() {
  const { name = "" } = useParams<{ name: string }>();
  const meta = getReportMeta(name);
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(VIEW_COST_PERM);

  const [filters, setFilters] = useState<FilterForm>(() => ({
    date_from: monthStartIso(),
    date_to: todayIso(),
    days: 90,
    overdue: false,
  }));
  const [form] = Form.useForm<FilterForm>();
  const download = useDownloadReportXlsx();

  const queryParams = useMemo((): ReportQueryParams | undefined => {
    if (!meta) {
      return undefined;
    }
    const params: ReportQueryParams = {};
    if (meta.supportsPeriod) {
      if (filters.date_from) {
        params.date_from = filters.date_from;
      }
      if (filters.date_to) {
        params.date_to = filters.date_to;
      }
    }
    if (meta.requiresClient && filters.client) {
      params.client = filters.client;
    }
    if (meta.supportsWarehouse && filters.warehouse) {
      params.warehouse = filters.warehouse;
    }
    if (meta.supportsDays && filters.days != null) {
      params.days = filters.days;
    }
    if (meta.supportsOverdue && filters.overdue) {
      params.overdue = true;
    }
    return params;
  }, [filters, meta]);

  const clientReady = !meta?.requiresClient || Boolean(filters.client);
  const costAllowed = !meta?.requiresViewCost || canViewCost;
  const enabled = Boolean(meta) && clientReady && costAllowed;

  const reportQuery = useReport(name, queryParams, enabled);

  if (!meta) {
    return (
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Alert type="error" showIcon message={`Неизвестный отчёт: ${name}`} />
        <Link to="/reports">← К списку отчётов</Link>
      </Space>
    );
  }

  if (meta.dedicatedPath) {
    return <Navigate to={meta.dedicatedPath} replace />;
  }

  if (meta.requiresViewCost && !canViewCost) {
    return (
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <Alert
          type="warning"
          showIcon
          message="Нет доступа к отчёту с себестоимостью"
          description={`Требуется право ${VIEW_COST_PERM} (BR-39).`}
        />
        <Link to="/reports">← К списку отчётов</Link>
      </Space>
    );
  }

  const onDownload = () => {
    if (!clientReady) {
      notification.warning({ message: "Укажите клиента" });
      return;
    }
    download.mutate(
      { name: meta.name, params: queryParams },
      {
        onError: (error) => {
          notification.error({
            message: getApiErrorDetail(error, "Не удалось выгрузить Excel"),
          });
        },
      },
    );
  };

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <div>
          <Typography.Title level={3} style={{ margin: 0 }}>
            {meta.title}
          </Typography.Title>
          <Typography.Text type="secondary">{meta.description}</Typography.Text>
        </div>
        <Space wrap>
          <Button onClick={onDownload} loading={download.isPending} disabled={!clientReady}>
            Excel
          </Button>
          <Link to="/reports">← К списку</Link>
        </Space>
      </Space>

      <Form<FilterForm>
        form={form}
        layout="inline"
        initialValues={filters}
        onFinish={(values) => {
          setFilters({
            date_from: values.date_from || monthStartIso(),
            date_to: values.date_to || todayIso(),
            client: values.client ?? null,
            warehouse: values.warehouse ?? null,
            days: values.days ?? 90,
            overdue: Boolean(values.overdue),
          });
        }}
        style={{ rowGap: 12 }}
      >
        {meta.supportsPeriod ? (
          <>
            <Form.Item name="date_from" label="С">
              <Input type="date" />
            </Form.Item>
            <Form.Item name="date_to" label="По">
              <Input type="date" />
            </Form.Item>
          </>
        ) : null}
        {meta.requiresClient ? (
          <Form.Item
            name="client"
            label="Клиент"
            rules={[{ required: true, message: "Укажите клиента" }]}
            style={{ minWidth: 240 }}
          >
            <EntitySelect entity="client" />
          </Form.Item>
        ) : null}
        {meta.supportsWarehouse ? (
          <Form.Item name="warehouse" label="Склад" style={{ minWidth: 220 }}>
            <EntitySelect
              entity="warehouse"
              params={filters.client ? { client: filters.client } : undefined}
            />
          </Form.Item>
        ) : null}
        {meta.supportsDays ? (
          <Form.Item name="days" label="Дней без движения">
            <InputNumber min={1} max={3650} />
          </Form.Item>
        ) : null}
        {meta.supportsOverdue ? (
          <Form.Item name="overdue" label="Только просроченные" valuePropName="checked">
            <Switch />
          </Form.Item>
        ) : null}
        <Form.Item>
          <Button type="primary" htmlType="submit" loading={reportQuery.isFetching}>
            Показать
          </Button>
        </Form.Item>
      </Form>

      {meta.requiresClient && !filters.client ? (
        <Alert type="info" showIcon message="Выберите клиента, чтобы загрузить отчёт" />
      ) : null}

      {reportQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message={getApiErrorDetail(reportQuery.error, "Не удалось загрузить отчёт")}
        />
      ) : null}

      {reportQuery.isFetching && !reportQuery.data ? <Spin /> : null}

      {reportQuery.data ? (
        <ReportBody name={meta.name} data={reportQuery.data} canViewCost={canViewCost} />
      ) : null}
    </Space>
  );
}

function ReportBody({
  name,
  data,
  canViewCost,
}: {
  name: string;
  data: unknown;
  canViewCost: boolean;
}) {
  switch (name) {
    case "orders-by-status":
      return <OrdersByStatusBody data={data as OrdersByStatusReport} />;
    case "overdue-orders":
      return <OverdueOrdersBody data={data as OverdueOrdersReport} />;
    case "avg-repair-time":
      return <AvgRepairTimeBody data={data as AvgRepairTimeReport} />;
    case "technician-output":
      return <TechnicianOutputBody data={data as TechnicianOutputReport} />;
    case "revenue":
      return <RevenueBody data={data as RevenueReport} />;
    case "gross-margin":
      return <GrossMarginBody data={data as GrossMarginReport} canViewCost={canViewCost} />;
    case "cash":
      return <CashBody data={data as CashPeriodReport} />;
    case "purchase-expenses":
      return <PurchaseExpensesBody data={data as PurchaseExpensesReport} />;
    case "stock-balances":
      return <StockBalancesBody data={data as StockBalancesReport} />;
    case "below-min-stock":
      return <BelowMinStockBody data={data as BelowMinStockReport} />;
    case "stale-lots":
      return <StaleLotsBody data={data as StaleLotsReport} />;
    case "parts-consumption":
      return <PartsConsumptionBody data={data as PartsConsumptionReport} />;
    case "client-stock":
      return <ClientStockBody data={data as ClientStockReport} />;
    case "client-repair-history":
      return <ClientRepairHistoryBody data={data as ClientRepairHistoryReport} />;
    case "client-consignment":
      return <ClientConsignmentBody data={data as ClientConsignmentReport} />;
    default:
      return <Alert type="warning" showIcon message="Нет шаблона отображения для этого отчёта" />;
  }
}

function OrdersByStatusBody({ data }: { data: OrdersByStatusReport }) {
  const columns: ColumnsType<OrdersByStatusReport["results"][number]> = [
    {
      title: "Статус",
      dataIndex: "status",
      render: (v: string) => statusLabel(v),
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
    <Table
      rowKey="status"
      size="middle"
      pagination={false}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет данных" }}
    />
  );
}

function OverdueOrdersBody({ data }: { data: OverdueOrdersReport }) {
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
      rowKey="order_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Просроченных заказов нет" }}
    />
  );
}

function AvgRepairTimeBody({ data }: { data: AvgRepairTimeReport }) {
  const columns: ColumnsType<AvgRepairTimeReport["results"][number]> = [
    { title: "Тип оборудования", dataIndex: "device_kind" },
    { title: "Заказов", dataIndex: "orders_count" },
    { title: "Средний срок, дней", dataIndex: "avg_days" },
  ];
  return (
    <Table
      rowKey="device_kind"
      size="middle"
      pagination={false}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет данных" }}
    />
  );
}

function TechnicianOutputBody({ data }: { data: TechnicianOutputReport }) {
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
      rowKey="technician_id"
      size="middle"
      pagination={false}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет данных" }}
    />
  );
}

function RevenueBody({ data }: { data: RevenueReport }) {
  const chartItems = [
    { key: "works", label: "Работы", value: data.works },
    { key: "parts", label: "Запчасти", value: data.parts },
    { key: "exchange", label: "Обмен", value: data.exchange },
    { key: "sales", label: "Продажи", value: data.sales },
  ];
  return (
    <Row gutter={[24, 24]}>
      <Col xs={24} lg={12}>
        <Card size="small" title="Документная выручка">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Работы">{formatMoney(data.works)}</Descriptions.Item>
            <Descriptions.Item label="Запчасти">{formatMoney(data.parts)}</Descriptions.Item>
            <Descriptions.Item label="Обмен">{formatMoney(data.exchange)}</Descriptions.Item>
            <Descriptions.Item label="Продажи">{formatMoney(data.sales)}</Descriptions.Item>
            <Descriptions.Item label="Скидки по заказам">
              {formatMoney(data.order_discounts)}
            </Descriptions.Item>
            <Descriptions.Item label="Итого по документам">
              <Typography.Text strong>{formatMoney(data.document_total)}</Typography.Text>
            </Descriptions.Item>
          </Descriptions>
        </Card>
      </Col>
      <Col xs={24} lg={12}>
        <Card size="small" title="Кассовая выручка (BR-29)">
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message="Залоги в кассовую выручку не входят."
          />
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Итого">
              <Typography.Text strong>{formatMoney(data.cash_revenue)}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Ремонт">{formatMoney(data.cash_repair)}</Descriptions.Item>
            <Descriptions.Item label="Продажи">{formatMoney(data.cash_sale)}</Descriptions.Item>
          </Descriptions>
        </Card>
      </Col>
      <Col span={24}>
        <Card size="small" title="Структура документной выручки">
          <BreakdownChart items={chartItems} />
        </Card>
      </Col>
    </Row>
  );
}

function GrossMarginBody({ data, canViewCost }: { data: GrossMarginReport; canViewCost: boolean }) {
  if (!canViewCost) {
    return null;
  }
  const columns: ColumnsType<GrossMarginReport["directions"][number]> = [
    {
      title: "Направление",
      dataIndex: "direction",
      render: (v: string) => MARGIN_DIRECTION_LABELS[v] ?? v,
    },
    {
      title: "Выручка",
      dataIndex: "revenue",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Себестоимость",
      dataIndex: "cost",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Маржа",
      dataIndex: "margin",
      render: (v: string) => formatMoney(v),
    },
  ];
  const chartItems = data.directions.map((row) => ({
    key: row.direction,
    label: MARGIN_DIRECTION_LABELS[row.direction] ?? row.direction,
    value: row.margin,
  }));
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Descriptions column={3} size="small">
        <Descriptions.Item label="Выручка">{formatMoney(data.total_revenue)}</Descriptions.Item>
        <Descriptions.Item label="Себестоимость">{formatMoney(data.total_cost)}</Descriptions.Item>
        <Descriptions.Item label="Маржа">
          <Typography.Text strong>{formatMoney(data.total_margin)}</Typography.Text>
        </Descriptions.Item>
      </Descriptions>
      <Row gutter={[24, 24]}>
        <Col xs={24} lg={14}>
          <Table
            rowKey="direction"
            size="middle"
            pagination={false}
            columns={columns}
            dataSource={data.directions}
          />
        </Col>
        <Col xs={24} lg={10}>
          <Card size="small" title="Структура маржи">
            <BreakdownChart items={chartItems} />
          </Card>
        </Col>
      </Row>
    </Space>
  );
}

function CashBody({ data }: { data: CashPeriodReport }) {
  return (
    <Row gutter={[24, 24]}>
      <Col xs={24} lg={12}>
        <Card size="small" title="Выручка (без залогов)">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Итого">
              <Typography.Text strong>{formatMoney(data.revenue)}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Ремонт">
              {formatMoney(data.revenue_by_kind.repair_revenue ?? "0")}
            </Descriptions.Item>
            <Descriptions.Item label="Продажи">
              {formatMoney(data.revenue_by_kind.sale_revenue ?? "0")}
            </Descriptions.Item>
            <Descriptions.Item label="Наличные">
              {formatMoney(data.revenue_by_method.cash ?? "0")}
            </Descriptions.Item>
            <Descriptions.Item label="Карта">
              {formatMoney(data.revenue_by_method.card ?? "0")}
            </Descriptions.Item>
            <Descriptions.Item label="Перевод">
              {formatMoney(data.revenue_by_method.transfer ?? "0")}
            </Descriptions.Item>
          </Descriptions>
        </Card>
      </Col>
      <Col xs={24} lg={12}>
        <Card size="small" title="Залоги и прочее">
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Залоги приход">
              {formatMoney(data.deposits_in)}
            </Descriptions.Item>
            <Descriptions.Item label="Залоги возврат">
              {formatMoney(data.deposits_out)}
            </Descriptions.Item>
            <Descriptions.Item label="Залоги в оплату">
              {formatMoney(data.deposits_applied)}
            </Descriptions.Item>
            <Descriptions.Item label="Залоги на руках">
              <Typography.Text type="warning">{formatMoney(data.deposits_on_hand)}</Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Расходы на закупки">
              {formatMoney(data.purchase_expenses)}
            </Descriptions.Item>
            <Descriptions.Item label="Прочий приход">
              {formatMoney(data.other_in)}
            </Descriptions.Item>
            <Descriptions.Item label="Прочий расход">
              {formatMoney(data.other_out)}
            </Descriptions.Item>
            <Descriptions.Item label="Баланс кассы">
              <Typography.Text strong>{formatMoney(data.balance)}</Typography.Text>
            </Descriptions.Item>
          </Descriptions>
        </Card>
      </Col>
    </Row>
  );
}

function PurchaseExpensesBody({ data }: { data: PurchaseExpensesReport }) {
  const columns: ColumnsType<PurchaseExpensesReport["results"][number]> = [
    { title: "Поставщик", dataIndex: "supplier_name" },
    {
      title: "Сумма",
      dataIndex: "amount",
      render: (v: string) => formatMoney(v),
    },
  ];
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <Typography.Text>
        Итого: <Typography.Text strong>{formatMoney(data.total)}</Typography.Text>
      </Typography.Text>
      <Table
        rowKey="supplier_id"
        size="middle"
        pagination={false}
        columns={columns}
        dataSource={data.results}
        locale={{ emptyText: "Нет закупок за период" }}
      />
    </Space>
  );
}

function StockBalancesBody({ data }: { data: StockBalancesReport }) {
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

function BelowMinStockBody({ data }: { data: BelowMinStockReport }) {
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
      rowKey="part_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Все позиции выше минимума" }}
    />
  );
}

function StaleLotsBody({ data }: { data: StaleLotsReport }) {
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
      rowKey="lot_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Залежавшихся партий нет" }}
    />
  );
}

function PartsConsumptionBody({ data }: { data: PartsConsumptionReport }) {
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
      rowKey="part_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Нет расхода за период" }}
    />
  );
}

function ClientStockBody({ data }: { data: ClientStockReport }) {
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
      rowKey={(row) => `${row.lot}-${row.warehouse_id}`}
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Остатков нет" }}
    />
  );
}

function ClientRepairHistoryBody({ data }: { data: ClientRepairHistoryReport }) {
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
      rowKey="order_id"
      size="middle"
      pagination={{ pageSize: 50 }}
      columns={columns}
      dataSource={data.results}
      locale={{ emptyText: "Заказов нет" }}
    />
  );
}

function ClientConsignmentBody({ data }: { data: ClientConsignmentReport }) {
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
