import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  Row,
  Space,
  Spin,
  Typography,
} from "antd";
import dayjs from "dayjs";
import { useState } from "react";

import { Link, useSearchParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useCashShiftReport } from "@/api/hooks/useCash";
import { formatMoney } from "@/shared/money";

type PeriodForm = {
  date_from?: string;
  date_to?: string;
};

function todayIso(): string {
  return dayjs().format("YYYY-MM-DD");
}

/**
 * Отчёт за смену: выручка отдельно от залогов (BR-28/29).
 * Все суммы только с сервера — без пересчёта.
 */
export function CashShiftReportPage() {
  const [resetCount, setResetCount] = useState(0);
  const [params, setParams] = useSearchParams();
  const hasPeriod = params.has("date_from") || params.has("date_to");
  const period = {
    date_from: hasPeriod ? params.get("date_from") || undefined : todayIso(),
    date_to: hasPeriod ? params.get("date_to") || undefined : todayIso(),
  };

  const reportQuery = useCashShiftReport({
    date_from: period.date_from,
    date_to: period.date_to,
  });

  const report = reportQuery.data;

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Отчёт за смену
        </Typography.Title>
        <Link to={"/cash" + (params.size ? "?" + params.toString() : "")}>← К журналу кассы</Link>
      </Space>

      <Form<PeriodForm>
        key={params.toString() + ":" + resetCount}
        layout="inline"
        initialValues={period}
        onFinish={(values) => {
          const next = new URLSearchParams();
          if (values.date_from) next.set("date_from", values.date_from);
          if (values.date_to) next.set("date_to", values.date_to);
          setParams(next);
          if (next.toString() === params.toString()) void reportQuery.refetch();
        }}
      >
        <Form.Item name="date_from" label="С">
          <Input type="date" />
        </Form.Item>
        <Form.Item
          name="date_to"
          label="По"
          dependencies={["date_from"]}
          rules={[
            ({ getFieldValue }) => ({
              async validator(_, end: string) {
                if (end && getFieldValue("date_from") > end)
                  throw new Error("Конец периода раньше начала");
              },
            }),
          ]}
        >
          <Input type="date" />
        </Form.Item>
        <Form.Item>
          <Button type="primary" htmlType="submit" loading={reportQuery.isFetching}>
            Показать
          </Button>
        </Form.Item>
        <Form.Item>
          <Button
            onClick={() => {
              const today = todayIso();
              if (period.date_from === today && period.date_to === today) {
                setResetCount((value) => value + 1);
                void reportQuery.refetch();
              }
              setParams({ date_from: today, date_to: today });
            }}
          >
            Сегодня
          </Button>
        </Form.Item>
      </Form>

      {reportQuery.isError ? (
        <Alert
          type="error"
          showIcon
          message={getApiErrorDetail(reportQuery.error, "Не удалось загрузить отчёт")}
        />
      ) : null}

      {reportQuery.isFetching && !report ? <Spin /> : null}

      {report ? (
        <Row gutter={[24, 24]}>
          <Col xs={24} lg={12}>
            <Card
              title="Выручка"
              size="small"
              styles={{ header: { background: "rgba(82, 196, 26, 0.08)" } }}
            >
              <Alert
                type="success"
                showIcon
                style={{ marginBottom: 16 }}
                message="Выручка от ремонта и продаж за вычетом возвратов."
              />
              <Descriptions column={1} size="small">
                <Descriptions.Item label="Итого выручка">
                  <Typography.Text strong style={{ fontSize: 18 }}>
                    {formatMoney(report.revenue)}
                  </Typography.Text>
                </Descriptions.Item>
                <Descriptions.Item label="Ремонт">
                  {formatMoney(report.revenue_by_kind.repair_revenue ?? "0")}
                </Descriptions.Item>
                <Descriptions.Item label="Продажи">
                  {formatMoney(report.revenue_by_kind.sale_revenue ?? "0")}
                </Descriptions.Item>
                <Descriptions.Item label="Наличные">
                  {formatMoney(report.revenue_by_method.cash ?? "0")}
                </Descriptions.Item>
                <Descriptions.Item label="Карта">
                  {formatMoney(report.revenue_by_method.card ?? "0")}
                </Descriptions.Item>
                <Descriptions.Item label="Перевод">
                  {formatMoney(report.revenue_by_method.transfer ?? "0")}
                </Descriptions.Item>
              </Descriptions>
            </Card>
          </Col>

          <Col xs={24} lg={12}>
            <Card
              title="Залоги и прочее"
              size="small"
              styles={{ header: { background: "rgba(250, 173, 20, 0.12)" } }}
            >
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 16 }}
                message="Остаток включает залоги, принятые до начала периода, за вычетом возвратов и зачётов."
              />
              <Descriptions column={1} size="small">
                <Descriptions.Item label="Залоги на конец периода">
                  <Typography.Text strong type="warning" style={{ fontSize: 18 }}>
                    {formatMoney(report.deposits_on_hand)}
                  </Typography.Text>
                </Descriptions.Item>
                <Descriptions.Item label="Расходы">
                  {formatMoney(report.expenses)}
                </Descriptions.Item>
                <Descriptions.Item label="Прочий приход">
                  {formatMoney(report.other_in)}
                </Descriptions.Item>
                <Descriptions.Item label="Изменение баланса">
                  <Typography.Text strong>{formatMoney(report.balance)}</Typography.Text>
                </Descriptions.Item>
              </Descriptions>
            </Card>
          </Col>
        </Row>
      ) : null}

      {report ? (
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Изменение баланса учитывает поступления и расходы по всем способам оплаты за выбранный
          период. Зачёт уже принятого залога повторно не учитывается.
        </Typography.Paragraph>
      ) : null}
    </Space>
  );
}
