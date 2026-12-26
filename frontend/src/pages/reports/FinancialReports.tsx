import { Table } from "@/components/AdaptiveTable";
import { useState } from "react";
import { Link } from "react-router-dom";
import { usePurchase, usePurchases } from "@/api/hooks/usePurchases";
import { Charges } from "../purchases/Charges";
import { useAuth } from "@/auth/useAuth";
import { PERM_VIEW_PURCHASE } from "@/shared/permissions";
import { Alert, Card, Col, Descriptions, Row, Space, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import type {
  CashPeriodReport,
  GrossMarginReport,
  PurchaseExpensesReport,
  RevenueReport,
} from "@/api/types";
import { formatMoney } from "@/shared/money";
import { BreakdownChart } from "./BreakdownChart";
import { MARGIN_DIRECTION_LABELS } from "./reportMeta";

export function RevenueBody({ data }: { data: RevenueReport }) {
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
          <p>Ремонт по дате выдачи, обмен по дате решения, продажи за вычетом возвратов периода.</p>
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
        <Card size="small" title="Кассовая выручка">
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message="По дате платежа, включая авансы и доплаты за прошлые ремонты. Возвраты уже вычтены. Залоги не входят."
          />
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Возвращено клиентам">
              {formatMoney(data.cash_refunds)}
            </Descriptions.Item>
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

export function GrossMarginBody({
  data,
  canViewCost,
}: {
  data: GrossMarginReport;
  canViewCost: boolean;
}) {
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
      <p>
        Валовая маржа по документам учитывает себестоимость и скидки. Ремонт попадает в период по
        дате выдачи. Операционные расходы не вычитаются.
      </p>
      <Descriptions column={{ xs: 1, md: 3 }} size="small">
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

export function CashBody({ data }: { data: CashPeriodReport }) {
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

function ExpenseDetail({ id }: { id: number }) {
  const doc = usePurchase(id);
  return doc.data?.charges ? (
    <Charges data={doc.data.charges} busy={false} />
  ) : doc.isPending ? (
    "Загрузка…"
  ) : (
    "Нет данных по себестоимости"
  );
}
function Documents({ supplier, from, to }: { supplier: number; from?: string; to?: string }) {
  const [page, set] = useState(1);
  const docs = usePurchases({
    supplier,
    status: "posted",
    date_from: from,
    date_to: to,
    page,
    page_size: 10,
  });
  return (
    <Table
      rowKey="id"
      loading={docs.isPending}
      dataSource={docs.data?.results}
      size="small"
      columns={[
        {
          title: "Закупка",
          render: (_, r) => (
            <Link to={"/purchases/" + r.id}>
              №{r.id} · {r.date}
            </Link>
          ),
        },
        { title: "Сумма", render: (_, r) => r.total && formatMoney(r.total) },
      ]}
      pagination={{
        total: docs.data?.count,
        current: page,
        onChange: set,
        pageSize: 10,
        showSizeChanger: false,
        hideOnSinglePage: true,
      }}
      expandable={{ expandedRowRender: (r) => <ExpenseDetail id={r.id} /> }}
    />
  );
}
export function PurchaseExpensesBody({
  data,
  from,
  to,
}: {
  data: PurchaseExpensesReport;
  from?: string;
  to?: string;
}) {
  const { hasPermission } = useAuth();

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
        expandable={
          hasPermission(PERM_VIEW_PURCHASE)
            ? {
                expandedRowRender: (r) => (
                  <Documents supplier={r.supplier_id} from={from} to={to} />
                ),
              }
            : undefined
        }
        size="middle"
        pagination={false}
        columns={columns}
        dataSource={data.results}
        locale={{ emptyText: "Нет закупок за период" }}
      />
    </Space>
  );
}
