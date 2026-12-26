import {
  OrdersByStatusBody,
  OverdueOrdersBody,
  AvgRepairTimeBody,
  TechnicianOutputBody,
} from "./RepairReports";
import { RevenueBody, GrossMarginBody, CashBody, PurchaseExpensesBody } from "./FinancialReports";
import {
  StockBalancesBody,
  BelowMinStockBody,
  StaleLotsBody,
  PartsConsumptionBody,
} from "./StockReports";
import { ClientStockBody, ClientRepairHistoryBody, ClientConsignmentBody } from "./ClientReports";
import { Alert, Button, Form, Input, InputNumber, Space, Spin, Switch, Typography } from "antd";
import { notification } from "@/shared/feedback";
import dayjs from "dayjs";
import { useMemo, useState } from "react";
import { Link, Navigate, useParams, useSearchParams } from "react-router-dom";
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
import { getReportMeta, VIEW_COST_PERM } from "./reportMeta";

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

/**
 * Универсальный просмотрщик отчёта: период, таблица/сводка, Excel.
 * Себестоимость скрыта без view_cost (BR-39); сервер — источник правды.
 */
export function ReportViewPage() {
  const { name = "" } = useParams<{ name: string }>();
  return <ReportView key={name} name={name} />;
}
function ReportView({ name }: { name: string }) {
  const meta = getReportMeta(name);
  const [dirty, setDirty] = useState(false);
  const { hasPermission } = useAuth();
  const canViewCost = hasPermission(VIEW_COST_PERM);

  const [params, setParams] = useSearchParams();
  const from = params.get("date_from"),
    to = params.get("date_to");
  const valid =
    from &&
    to &&
    dayjs(from).format("YYYY-MM-DD") === from &&
    dayjs(to).format("YYYY-MM-DD") === to &&
    from <= to;
  const [filters, updateFilters] = useState<FilterForm>(() => ({
    date_from: valid ? from : monthStartIso(),
    date_to: valid ? to : todayIso(),
    days: 90,
    overdue: false,
  }));
  function setFilters(values: FilterForm) {
    updateFilters(values);
    if (meta?.supportsPeriod && values.date_from && values.date_to)
      setParams({ date_from: values.date_from, date_to: values.date_to }, { replace: true });
  }
  const [form] = Form.useForm<FilterForm>();
  const selectedClient = Form.useWatch("client", form);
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
          <Button
            onClick={onDownload}
            loading={download.isPending}
            disabled={!clientReady || dirty || !reportQuery.isSuccess || reportQuery.isFetching}
          >
            Excel
          </Button>
          <Link to="/reports">← К списку</Link>
        </Space>
      </Space>

      <Form<FilterForm>
        form={form}
        layout="inline"
        initialValues={filters}
        onValuesChange={(changed) => {
          setDirty(true);
          if ("client" in changed && meta.supportsWarehouse) form.setFieldValue("warehouse", null);
        }}
        onFinish={(values) => {
          if (values.date_from && values.date_to && values.date_from > values.date_to) {
            form.setFields([{ name: "date_to", errors: ["Дата окончания раньше начала периода"] }]);
            return;
          }
          setDirty(false);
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
            <Form.Item
              name="date_from"
              label="С"
              rules={[{ required: true, message: "Укажите начало периода" }]}
            >
              <Input type="date" />
            </Form.Item>
            <Form.Item
              name="date_to"
              label="По"
              rules={[{ required: true, message: "Укажите конец периода" }]}
            >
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
              disabled={meta.requiresClient && !selectedClient}
              params={selectedClient ? { client: selectedClient } : undefined}
            />
          </Form.Item>
        ) : null}
        {meta.supportsDays ? (
          <Form.Item
            name="days"
            label="Дней без движения"
            rules={[
              {
                required: true,
                type: "integer",
                min: 1,
                max: 3650,
                message: "От 1 до 3650 целых дней",
              },
            ]}
          >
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
        <Button
          onClick={() => {
            const defaults = {
              date_from: monthStartIso(),
              date_to: todayIso(),
              days: 90,
              overdue: false,
              client: null,
              warehouse: null,
            };
            form.resetFields();
            form.setFieldsValue(defaults);
            setFilters(defaults);
            setDirty(false);
          }}
        >
          Сбросить
        </Button>
      </Form>
      {dirty && (
        <Alert
          type="info"
          message="Фильтры изменены. Нажмите «Показать», чтобы обновить отчёт и выгрузить Excel."
        />
      )}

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

      {!dirty && reportQuery.isSuccess && ["cash", "revenue", "gross-margin"].includes(name) && (
        <Space wrap>
          <strong>
            {dayjs(filters.date_from).format("DD.MM.YYYY")} —{" "}
            {dayjs(filters.date_to).format("DD.MM.YYYY")}
          </strong>
          {name !== "revenue" && (
            <Link to={`/reports/revenue?date_from=${filters.date_from}&date_to=${filters.date_to}`}>
              Выручка и возвраты
            </Link>
          )}
          {name !== "cash" && (
            <Link to={`/reports/cash?date_from=${filters.date_from}&date_to=${filters.date_to}`}>
              Касса и залоги
            </Link>
          )}
          {name !== "gross-margin" && canViewCost && (
            <Link
              to={`/reports/gross-margin?date_from=${filters.date_from}&date_to=${filters.date_to}`}
            >
              Валовая маржа
            </Link>
          )}
          <Link
            to={`/orders?status=issued&issued_from=${filters.date_from}&issued_to=${filters.date_to}`}
          >
            Выданные заказы
          </Link>
        </Space>
      )}
      {!dirty && reportQuery.isSuccess && reportQuery.data ? (
        <ReportBody
          period={filters}
          name={meta.name}
          data={reportQuery.data}
          canViewCost={canViewCost}
        />
      ) : null}
    </Space>
  );
}

function ReportBody({
  period,
  name,
  data,
  canViewCost,
}: {
  period: FilterForm;
  name: string;
  data: unknown;
  canViewCost: boolean;
}) {
  switch (name) {
    case "orders-by-status":
      return (
        <OrdersByStatusBody
          from={period.date_from}
          to={period.date_to}
          data={data as OrdersByStatusReport}
        />
      );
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
      return (
        <PurchaseExpensesBody
          from={period.date_from}
          to={period.date_to}
          data={data as PurchaseExpensesReport}
        />
      );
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
