import { Table } from "@/components/AdaptiveTable";
import {
  Alert,
  Button,
  Col,
  DatePicker,
  Descriptions,
  Modal,
  Row,
  Space,
  Spin,
  Tag,
  Typography,
} from "antd";
import Decimal from "decimal.js";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useDownloadReportXlsx } from "@/api/hooks/useReports";
import { useElectronicsReport } from "@/api/hooks/useElectronicsReport";
import { ORDER_STATUS_LABELS } from "@/shared/labels";
import type { OrderStatus } from "@/api/types";
import { formatMoney } from "@/shared/money";
import { formatQuantity } from "@/shared/quantity";

export function ElectronicsReportDialog({ close }: { close: () => void }) {
  const [period, setPeriod] = useState<{ date_from?: string; date_to?: string }>({});
  const [page, setPage] = useState(1);
  const xlsx = useDownloadReportXlsx();
  const report = useElectronicsReport({ ...period, page, page_size: 25 });
  const data = report.data;
  return (
    <Modal title="Аналитика ремонтов и склада" open width={1100} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle">
        <Space wrap>
          <DatePicker.RangePicker
            onChange={(_, [from, to]) => {
              setPeriod({ date_from: from || undefined, date_to: to || undefined });
              setPage(1);
            }}
          />
          <Button
            loading={xlsx.isPending}
            disabled={!report.isSuccess || report.isFetching}
            onClick={() => xlsx.mutate({ name: "electronics", params: period })}
          >
            Выгрузить Excel
          </Button>
        </Space>
        {xlsx.error && <Alert type="error" message={getApiErrorDetail(xlsx.error)} />}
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
                  <Descriptions.Item label="Повторные за 90 дней">
                    {data.activity.repeated_90d}
                  </Descriptions.Item>
                  <Descriptions.Item label="Неремонтопригодные / отказ">
                    {data.activity.irreparable} / {data.activity.declined}
                  </Descriptions.Item>
                  <Descriptions.Item label="Протоколы успешно / неуспешно">
                    {data.repairs.passed} / {data.repairs.failed}
                  </Descriptions.Item>
                  <Descriptions.Item label="Зафиксированный труд, мин">
                    {data.activity.labor_minutes ?? "Нет данных"}
                  </Descriptions.Item>
                  <Descriptions.Item label="Строки работ со временем / без времени">
                    {data.activity.work_lines_with_duration} /{" "}
                    {data.activity.work_lines_without_duration}
                  </Descriptions.Item>
                  <Descriptions.Item label="Зафиксированные аналоги · заказы / строки">
                    {data.activity.alternative_orders} / {data.activity.alternative_lines}
                  </Descriptions.Item>
                </Descriptions>
              </Col>
            </Row>
            <Row gutter={[16, 16]}>
              <Col xs={24} lg={12}>
                <Table
                  size="small"
                  title={() => "Время по этапам"}
                  rowKey="status"
                  pagination={false}
                  dataSource={data.activity.stages}
                  columns={[
                    {
                      title: "Этап",
                      render: (_, item) =>
                        ORDER_STATUS_LABELS[item.status as OrderStatus] ?? item.status,
                    },
                    { title: "Интервалы", dataIndex: "interval_count" },
                    { title: "Часы", render: (_, item) => (item.seconds / 3600).toFixed(1) },
                  ]}
                />
              </Col>
              <Col xs={24} lg={12}>
                <Table
                  size="small"
                  title={() => "Загрузка мастеров"}
                  rowKey={(row) => row.technician ?? "unassigned"}
                  pagination={false}
                  dataSource={data.activity.workload}
                  columns={[
                    { title: "Мастер", dataIndex: "name" },
                    { title: "Сейчас в работе", dataIndex: "active" },
                    { title: "Выдано за период", dataIndex: "issued" },
                  ]}
                />
              </Col>
            </Row>
            {data.activity.defects.length > 0 && (
              <Table
                size="small"
                title={() => "Брак по причинам"}
                rowKey={(row) => `${row.reason}:${row.unit}`}
                dataSource={data.activity.defects}
                columns={[
                  { title: "Причина", dataIndex: "reason" },
                  {
                    title: "Количество",
                    render: (_, row) => `${formatQuantity(row.quantity)} ${row.unit}`,
                  },
                ]}
              />
            )}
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
            <Table
              size="small"
              rowKey="article"
              dataSource={data.stock}
              pagination={{
                current: page,
                total: data.stock_rows,
                pageSize: 25,
                onChange: setPage,
                showSizeChanger: false,
              }}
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
