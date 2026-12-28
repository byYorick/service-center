import { Table } from "@/components/AdaptiveTable";
import { routeId } from "@/shared/routeId";
import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  Input,
  Row,
  Select,
  Space,
  Spin,
  Typography,
} from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useClient } from "@/api/hooks/useClients";
import { useCreateInventory } from "@/api/hooks/useInventories";
import { useClientConsignmentReport, useClientStock } from "@/api/hooks/useClientStock";
import { useClientWarehouses } from "@/api/hooks/useWarehouses";
import type { ClientConsignmentLine, ClientStockRow } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { canManageClientStock } from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";

type PeriodForm = {
  warehouse?: number;
  date_from?: string;
  date_to?: string;
};

const RECON_FILTER_KEYS = ["warehouse"];

export function ClientStockReconciliationPage() {
  const { id } = useParams();
  const validId = routeId(id);
  const navigate = useNavigate();
  const { role } = useAuth();
  const canManage = canManageClientStock(role);

  const clientQuery = useClient(validId);
  const warehousesQuery = useClientWarehouses(validId, {
    page_size: 200,
    is_active: true,
  });

  const [period, setPeriod] = useState<PeriodForm>({});
  const [form] = Form.useForm<PeriodForm>();

  const stockParams = useDataTableParams({ prefix: "rec", filterKeys: RECON_FILTER_KEYS });
  const stockQuery = useClientStock(validId, {
    ...stockParams.apiParams,
    warehouse: period.warehouse ?? stockParams.apiParams.warehouse,
  });

  const reportQuery = useClientConsignmentReport(
    validId
      ? {
          client: validId,
          warehouse: period.warehouse,
          date_from: period.date_from,
          date_to: period.date_to,
        }
      : undefined,
    Boolean(validId),
  );

  const createInventory = useCreateInventory();

  const warehouseOptions = useMemo(
    () =>
      (warehousesQuery.data?.results ?? []).map((w) => ({
        value: w.id,
        label: w.name,
      })),
    [warehousesQuery.data?.results],
  );

  if (!validId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор клиента" />;
  }

  if (clientQuery.isLoading) {
    return <Spin />;
  }

  const clientName = clientQuery.data?.name ?? `Клиент #${validId}`;
  const report = reportQuery.data;

  const stockColumns: ColumnsType<ClientStockRow> = [
    { title: "Артикул", dataIndex: "part_article", key: "part_article" },
    { title: "Наименование", dataIndex: "part_name", key: "part_name" },
    { title: "Штрихкод", dataIndex: "barcode", key: "barcode" },
    { title: "Склад", dataIndex: "warehouse_name", key: "warehouse_name" },
    {
      title: "Учётный остаток",
      dataIndex: "quantity",
      key: "quantity",
      render: (v: string) => formatQuantity(v),
    },
  ];

  const lineColumns: ColumnsType<ClientConsignmentLine> = [
    {
      title: "Артикул",
      dataIndex: "part_article",
      key: "part_article",
    },
    {
      title: "Наименование",
      dataIndex: "part_name",
      key: "part_name",
    },
    {
      title: "Партия",
      dataIndex: "lot",
      key: "lot",
      render: (v: number) => <Link to={`/stock/lots/${v}`}>{v}</Link>,
    },
    {
      title: "Начало",
      dataIndex: "opening",
      key: "opening",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Приход",
      dataIndex: "receipts",
      key: "receipts",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "В ремонт",
      dataIndex: "taken_for_repair",
      key: "taken_for_repair",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "В заказы",
      dataIndex: "issued_to_orders",
      key: "issued_to_orders",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Возврат",
      dataIndex: "returned",
      key: "returned",
      render: (v: string) => formatQuantity(v),
    },
    {
      title: "Конец",
      dataIndex: "closing",
      key: "closing",
      render: (v: string) => formatQuantity(v),
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Space direction="vertical" size={4}>
          <Link to={`/clients/${validId}?tab=stock`}>← К складу клиента</Link>
          <Typography.Title level={3} style={{ margin: 0 }}>
            Сверка остатков · {clientName}
          </Typography.Title>
        </Space>
        {canManage ? (
          <Space wrap>
            <PrintDocumentButton
              documentType="consignment_usage_report"
              objectId={validId}
              label="Отчёт PDF"
              query={{
                warehouse: period.warehouse,
                date_from: period.date_from,
                date_to: period.date_to,
              }}
            />
            <Button
              type="primary"
              disabled={!period.warehouse}
              loading={createInventory.isPending}
              onClick={async () => {
                if (!period.warehouse) {
                  notification.error({ message: "Выберите склад клиента" });
                  return;
                }
                try {
                  // Инвентаризация по складу клиента предзаполняет акт сверки (контракт 07).
                  const created = await createInventory.mutateAsync({
                    warehouse: period.warehouse,
                    comment: `Сверка давальческих клиента ${clientName}`,
                  });
                  notification.success({ message: "Черновик инвентаризации создан" });
                  navigate(`/stock/inventories/${created.id}`);
                } catch (error) {
                  notification.error({
                    message: getApiErrorDetail(error, "Не удалось создать сверку"),
                  });
                }
              }}
            >
              Создать акт сверки
            </Button>
          </Space>
        ) : (
          <PrintDocumentButton
            documentType="consignment_usage_report"
            objectId={validId}
            label="Отчёт PDF"
            query={{
              warehouse: period.warehouse,
              date_from: period.date_from,
              date_to: period.date_to,
            }}
          />
        )}
      </Space>

      <Form<PeriodForm>
        form={form}
        layout="inline"
        onFinish={(values) => {
          setPeriod(values);
          stockParams.setFilter(
            "warehouse",
            values.warehouse != null ? String(values.warehouse) : null,
          );
        }}
      >
        <Form.Item name="warehouse" label="Склад">
          <Select
            allowClear
            placeholder="Все склады"
            style={{ width: 240 }}
            options={warehouseOptions}
          />
        </Form.Item>
        <Form.Item name="date_from" label="С">
          <Input type="datetime-local" style={{ width: 220 }} />
        </Form.Item>
        <Form.Item name="date_to" label="По">
          <Input type="datetime-local" style={{ width: 220 }} />
        </Form.Item>
        <Form.Item>
          <Button type="primary" htmlType="submit">
            Применить
          </Button>
        </Form.Item>
      </Form>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={10}>
          <Card title="Итоги за период" size="small" loading={reportQuery.isFetching}>
            {reportQuery.isError ? (
              <Alert
                type="warning"
                showIcon
                message={getApiErrorDetail(
                  reportQuery.error,
                  "Отчёт временно недоступен — смотрите учётные остатки",
                )}
              />
            ) : report ? (
              <Descriptions column={1} size="small">
                <Descriptions.Item label="Остаток на начало">
                  {formatQuantity(report.opening_balance)}
                </Descriptions.Item>
                <Descriptions.Item label="Приходы">
                  {formatQuantity(report.receipts)}
                </Descriptions.Item>
                <Descriptions.Item label="Заборы в ремонт">
                  {formatQuantity(report.taken_for_repair)}
                </Descriptions.Item>
                <Descriptions.Item label="Списано в заказы">
                  {formatQuantity(report.issued_to_orders)}
                </Descriptions.Item>
                <Descriptions.Item label="Возвраты">
                  {formatQuantity(report.returned)}
                </Descriptions.Item>
                <Descriptions.Item label="Остаток на конец">
                  <Typography.Text strong>{formatQuantity(report.closing_balance)}</Typography.Text>
                </Descriptions.Item>
                <Descriptions.Item label="Сумма движений">
                  {formatQuantity(report.movements_sum)}
                </Descriptions.Item>
              </Descriptions>
            ) : (
              <Typography.Text type="secondary">
                Задайте период и нажмите «Применить»
              </Typography.Text>
            )}
          </Card>
        </Col>
        <Col xs={24} lg={14}>
          <Card title="Детализация отчёта" size="small">
            <Table<ClientConsignmentLine>
              size="small"
              rowKey={(row) => `${row.lot}-${row.part}`}
              columns={lineColumns}
              dataSource={report?.lines ?? []}
              pagination={false}
              locale={{ emptyText: "Нет строк отчёта" }}
              scroll={{ y: 280 }}
            />
          </Card>
        </Col>
      </Row>

      <Typography.Title level={5} style={{ margin: 0 }}>
        Учётные остатки
      </Typography.Title>
      <DataTable<ClientStockRow>
        rowKey={(row) => `${row.lot}-${row.warehouse}`}
        columns={stockColumns}
        dataSource={stockQuery.data?.results}
        loading={stockQuery.isFetching}
        error={stockQuery.error}
        total={stockQuery.data?.count}
        page={stockParams.params.page}
        pageSize={stockParams.params.pageSize}
        ordering={stockParams.params.ordering}
        onPageChange={stockParams.setPage}
        onOrderingChange={stockParams.setOrdering}
        emptyText="Нет остатков для сверки"
      />
    </Space>
  );
}
