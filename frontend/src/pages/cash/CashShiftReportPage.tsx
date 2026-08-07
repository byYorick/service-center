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
import { Link } from "react-router-dom";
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
  const [period, setPeriod] = useState<PeriodForm>({
    date_from: todayIso(),
    date_to: todayIso(),
  });
  const [form] = Form.useForm<PeriodForm>();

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
        <Link to="/cash">← К журналу кассы</Link>
      </Space>

      <Form<PeriodForm>
        form={form}
        layout="inline"
        initialValues={period}
        onFinish={(values) => {
          setPeriod({
            date_from: values.date_from || todayIso(),
            date_to: values.date_to || todayIso(),
          });
        }}
      >
        <Form.Item name="date_from" label="С">
          <Input type="date" />
        </Form.Item>
        <Form.Item name="date_to" label="По">
          <Input type="date" />
        </Form.Item>
        <Form.Item>
          <Button type="primary" htmlType="submit" loading={reportQuery.isFetching}>
            Показать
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
                message="Выручка — только ремонт и продажи (BR-29). Залоги сюда не входят."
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
                message="Залоги на руках — не выручка. Это деньги клиентов на хранении (BR-28)."
              />
              <Descriptions column={1} size="small">
                <Descriptions.Item label="Залоги на руках">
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
                <Descriptions.Item label="Баланс кассы">
                  <Typography.Text strong>{formatMoney(report.balance)}</Typography.Text>
                </Descriptions.Item>
              </Descriptions>
            </Card>
          </Col>
        </Row>
      ) : null}

      {report ? (
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Не складывайте выручку и залоги: для кассира это разные статьи. Баланс включает физическую
          наличность с учётом залогов, выручка — только продажи и ремонты.
        </Typography.Paragraph>
      ) : null}
    </Space>
  );
}
