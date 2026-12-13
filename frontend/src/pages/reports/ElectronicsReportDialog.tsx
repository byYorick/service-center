import {
  Alert,
  Col,
  DatePicker,
  Descriptions,
  Modal,
  Row,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import Decimal from "decimal.js";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useElectronicsReport } from "@/api/hooks/useElectronicsReport";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

export function ElectronicsReportDialog({ close }: { close: () => void }) {
  const [period, setPeriod] = useState<{ date_from?: string; date_to?: string }>({});
  const report = useElectronicsReport(period);
  const data = report.data;
  return (
    <Modal title="Аналитика ремонтов и склада" open width={1100} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle">
        <DatePicker.RangePicker
          onChange={(_, [from, to]) =>
            setPeriod({ date_from: from || undefined, date_to: to || undefined })
          }
        />
        {report.isLoading && <Spin />}
        {report.error && <Alert type="error" message={getApiErrorDetail(report.error)} />}
        {data && (
          <>
            <Typography.Text type="secondary">
              Период с {data.date_from} по {data.date_to}
            </Typography.Text>
            <Row gutter={[16, 16]}>
              <Col xs={24} lg={13}>
                <Descriptions title="Проведённые суммы" column={1} size="small">
                  <Descriptions.Item label="Кассовая выручка">
                    {formatMoney(data.cash_revenue)}
                  </Descriptions.Item>
                  <Descriptions.Item label="Изменение остатка кассы">
                    {formatMoney(data.cash_period_net)}
                  </Descriptions.Item>
                  <Descriptions.Item label="Выручка по документам">
                    {formatMoney(data.document_revenue)}
                  </Descriptions.Item>
                  <Descriptions.Item label="Себестоимость по документам">
                    {formatMoney(data.document_cost)}
                  </Descriptions.Item>
                  <Descriptions.Item label="Валовая маржа">
                    {formatMoney(data.gross_margin)}
                  </Descriptions.Item>
                </Descriptions>
              </Col>
              <Col xs={24} lg={11}>
                <Descriptions title="Ремонты" column={1} size="small">
                  <Descriptions.Item label="Выдано после ремонта">
                    {data.repairs.issued}
                  </Descriptions.Item>
                  <Descriptions.Item label="Из них гарантийные">
                    {data.repairs.warranty}
                  </Descriptions.Item>
                  <Descriptions.Item label="Себестоимость гарантийных запчастей">
                    {formatMoney(data.repairs.warranty_part_cost)}
                  </Descriptions.Item>
                  <Descriptions.Item label="Среднее время ремонта, ч">
                    {(data.repairs.average_seconds / 3600).toFixed(1)}
                  </Descriptions.Item>
                  <Descriptions.Item label="Протоколы успешно / неуспешно">
                    {data.repairs.passed} / {data.repairs.failed}
                  </Descriptions.Item>
                </Descriptions>
              </Col>
            </Row>
            <Typography.Title level={5}>Основной склад</Typography.Title>
            <Descriptions size="small" column={{ xs: 1, lg: 2 }}>
              <Descriptions.Item label="Оборот запаса за период">
                {data.stock_turnover ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label="Позиций без движения 90 дней">
                {data.stale_parts}
              </Descriptions.Item>
              <Descriptions.Item label="Средняя стоимость запаса">
                {formatMoney(data.average_stock_cost)}
              </Descriptions.Item>
              <Descriptions.Item label="Себестоимость расхода">
                {formatMoney(data.consumed_stock_cost)}
              </Descriptions.Item>
            </Descriptions>
            {data.stock_rows > data.stock.length && (
              <Alert
                type="info"
                message={`Показано ${data.stock.length} из ${data.stock_rows} позиций. Сначала позиции ниже минимального остатка.`}
              />
            )}
            <Table
              size="small"
              rowKey="article"
              dataSource={data.stock}
              scroll={{ x: 810 }}
              columns={[
                {
                  title: "Номенклатура",
                  render: (_, item) => `${item.article} · ${item.name}, ${item.unit}`,
                },
                { title: "Физически", render: (_, item) => formatQuantity(item.physical) },
                { title: "Резерв", render: (_, item) => formatQuantity(item.reserved) },
                {
                  title: "Свободно",
                  render: (_, item) => (
                    <Tag
                      color={new Decimal(item.available).lt(item.min_stock) ? "orange" : "green"}
                    >
                      {formatQuantity(item.available)}
                    </Tag>
                  ),
                },
                { title: "Карантин", render: (_, item) => formatQuantity(item.quarantine) },
                { title: "Выдано", render: (_, item) => formatQuantity(item.issued) },
                {
                  title: "Расход за период",
                  render: (_, item) => formatQuantity(item.net_consumption),
                },
                {
                  title: "Списания за период",
                  render: (_, item) => formatQuantity(item.written_off),
                },
                {
                  title: "Последнее движение",
                  render: (_, item) =>
                    item.last_movement
                      ? new Date(item.last_movement).toLocaleDateString("ru-RU")
                      : "—",
                },
              ]}
            />
          </>
        )}
      </Space>
    </Modal>
  );
}
