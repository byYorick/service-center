import {
  Alert,
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
} from "antd";
import Decimal from "decimal.js";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "@/auth/useAuth";
import { getApiErrorDetail } from "@/api/errors";
import {
  type Deficit,
  type Request,
  useProcurementList,
  usePurchaseRequestMutation,
} from "@/api/hooks/useProcurement";
import { DocumentImportDialog } from "@/components/DocumentImportDialog";
import { notification } from "@/shared/feedback";
import {
  PERM_ADD_PURCHASE,
  PERM_CHANGE_PURCHASE,
  PERM_VIEW_COST,
  PERM_VIEW_PURCHASE,
} from "@/shared/permissions";
import { formatQuantity } from "@/shared/quantity";
import { OffersPanel } from "./OffersPanel";
import { ReceiptForm, RequestForm } from "./RequestForms";

const REQUEST_LABELS = { draft: "Черновик", confirmed: "Подтверждена", cancelled: "Отменена" };

function DeficitPanel({ onOrder }: { onOrder?: (row: Deficit) => void }) {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const list = useProcurementList("/procurement/deficit/", { page, search });
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Input.Search
        allowClear
        placeholder="Артикул или наименование"
        onSearch={(value) => {
          setSearch(value);
          setPage(1);
        }}
      />
      {list.error && <Alert type="error" message={getApiErrorDetail(list.error)} />}
      <Table<Deficit>
        rowKey="part"
        dataSource={list.data?.results}
        loading={list.isFetching}
        scroll={{ x: 1370 }}
        locale={{ emptyText: "Дефицита нет" }}
        pagination={{
          current: page,
          pageSize: 25,
          total: list.data?.count,
          showSizeChanger: false,
          onChange: setPage,
        }}
        columns={[
          { title: "Номенклатура", render: (_, row) => `${row.article} · ${row.name}` },
          { title: "Физически своё", dataIndex: "physical", render: formatQuantity },
          { title: "Свободно", dataIndex: "available", render: formatQuantity },
          { title: "В резерве", dataIndex: "reserved", render: formatQuantity },
          { title: "Выдано", dataIndex: "issued", render: formatQuantity },
          { title: "Карантин", dataIndex: "quarantine", render: formatQuantity },
          { title: "До минимума", dataIndex: "minimum_shortage", render: formatQuantity },
          { title: "Ожидается", dataIndex: "expected", render: formatQuantity },
          { title: "Потребность", dataIndex: "demand", render: formatQuantity },
          { title: "Для ремонта", dataIndex: "repair_shortage", render: formatQuantity },
          { title: "Срочно", dataIndex: "urgent_shortage", render: formatQuantity },
          { title: "К закупке", dataIndex: "suggested", render: formatQuantity },
          {
            title: "",
            render: (_, row) =>
              onOrder && <Button onClick={() => onOrder(row)}>Создать заявку</Button>,
          },
        ]}
      />
    </Space>
  );
}

function RequestsPanel({ editable, canCreate }: { editable: boolean; canCreate: boolean }) {
  const [page, setPage] = useState(1);
  const [params, setParams] = useSearchParams();
  const order = params.get("order") || undefined;
  const list = useProcurementList("/purchase-requests/", { page, order });
  const mutation = usePurchaseRequestMutation();
  const [receipt, setReceipt] = useState<Request>();
  const [cancel, setCancel] = useState<Request>();
  const [form] = Form.useForm<{ reason: string }>();
  async function change(action: "confirm" | "cancel", id: number, reason = "") {
    try {
      await mutation.mutateAsync(action === "confirm" ? { action, id } : { action, id, reason });
      setCancel(undefined);
      form.resetFields();
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error) });
    }
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {order && (
        <Tag
          closable
          onClose={() => {
            setPage(1);
            setParams({ tab: "requests" });
          }}
        >
          Заявки по заказу #{order}
        </Tag>
      )}
      {list.error && <Alert type="error" message={getApiErrorDetail(list.error)} />}
      <Table<Request>
        rowKey="id"
        dataSource={list.data?.results}
        loading={list.isFetching}
        scroll={{ x: 700 }}
        pagination={{
          current: page,
          pageSize: 25,
          total: list.data?.count,
          showSizeChanger: false,
          onChange: setPage,
        }}
        expandable={{
          expandedRowRender: (row) => (
            <>
              {row.comment && <Typography.Paragraph>{row.comment}</Typography.Paragraph>}
              {row.cancellation_reason && (
                <Typography.Paragraph>{row.cancellation_reason}</Typography.Paragraph>
              )}
              <Table
                rowKey="id"
                size="small"
                pagination={false}
                dataSource={row.items}
                columns={[
                  {
                    title: "Номенклатура",
                    render: (_, item) => `${item.part_article} · ${item.part_name}`,
                  },
                  {
                    title: "Заказ",
                    render: (_, item) =>
                      item.order_id ? (
                        <Link to={`/orders/${item.order_id}`}>{item.order_number}</Link>
                      ) : (
                        "—"
                      ),
                  },
                  { title: "План", dataIndex: "quantity", render: formatQuantity },
                  { title: "Получено", dataIndex: "received", render: formatQuantity },
                  { title: "В черновиках", dataIndex: "drafted", render: formatQuantity },
                  {
                    title: "Цена предложения",
                    render: (_, item) =>
                      item.quoted_price ? `${item.quoted_price} ${item.quoted_currency}` : "—",
                  },
                ]}
              />
            </>
          ),
        }}
        columns={[
          { title: "Заявка", render: (_, row) => `№${row.id}` },
          { title: "Поставщик", dataIndex: "supplier_name" },
          { title: "Ожидаемая дата", dataIndex: "expected_on" },
          {
            title: "Статус",
            render: (_, row) => (
              <Tag color={row.overdue ? "warning" : row.fully_received ? "success" : undefined}>
                {row.fully_received
                  ? "Получена"
                  : row.overdue
                    ? "Просрочена"
                    : REQUEST_LABELS[row.status]}
              </Tag>
            ),
          },
          {
            title: "",
            render: (_, row) => (
              <Space wrap>
                {editable && row.status === "draft" && (
                  <Popconfirm
                    title="Подтвердить заявку?"
                    okText="Подтвердить"
                    cancelText="Назад"
                    onConfirm={() => change("confirm", row.id)}
                  >
                    <Button loading={mutation.isPending}>Подтвердить</Button>
                  </Popconfirm>
                )}
                {canCreate &&
                  row.status === "confirmed" &&
                  row.items.some((item) =>
                    new Decimal(item.quantity).minus(item.received).gt(item.drafted),
                  ) && <Button onClick={() => setReceipt(row)}>Оформить приход</Button>}
                {editable && row.status !== "cancelled" && !row.fully_received && (
                  <Button danger type="link" onClick={() => setCancel(row)}>
                    Отменить заявку
                  </Button>
                )}
              </Space>
            ),
          },
        ]}
      />
      {receipt && <ReceiptForm request={receipt} onClose={() => setReceipt(undefined)} />}
      {cancel && (
        <Modal
          open
          title="Отмена заявки"
          onCancel={() => {
            setCancel(undefined);
            form.resetFields();
          }}
          onOk={() => form.submit()}
          okText="Отменить заявку"
          cancelText="Назад"
          confirmLoading={mutation.isPending}
        >
          <Form
            form={form}
            layout="vertical"
            onFinish={({ reason }) => change("cancel", cancel.id, reason)}
          >
            <Form.Item name="reason" label="Причина" rules={[{ required: true, whitespace: true }]}>
              <Input.TextArea maxLength={500} />
            </Form.Item>
          </Form>
        </Modal>
      )}
    </Space>
  );
}

export function ProcurementPage() {
  const { hasPermission, role } = useAuth();
  const [showImport, setShowImport] = useState(false);
  const [params, setParams] = useSearchParams();
  const [request, setRequest] = useState<Deficit | true>();
  const canCreate = hasPermission(PERM_ADD_PURCHASE);
  const editable = hasPermission(PERM_CHANGE_PURCHASE);
  if (!hasPermission(PERM_VIEW_PURCHASE) || !hasPermission(PERM_VIEW_COST)) {
    return <Alert type="error" message="Недостаточно прав для просмотра снабжения" />;
  }
  const active = params.get("tab") ?? "deficit";
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Снабжение
        </Typography.Title>
        {role === "admin" && <Button onClick={() => setShowImport(true)}>Импорт документов</Button>}
        {showImport && (
          <DocumentImportDialog initialKind="purchase" close={() => setShowImport(false)} />
        )}
        {canCreate && (
          <Button type="primary" onClick={() => setRequest(true)}>
            Новая заявка
          </Button>
        )}
      </Space>
      <Tabs
        activeKey={active}
        onChange={(tab) => setParams({ tab })}
        destroyOnHidden
        items={[
          {
            key: "deficit",
            label: "Дефицит",
            children: <DeficitPanel onOrder={canCreate ? setRequest : undefined} />,
          },
          { key: "offers", label: "Предложения", children: <OffersPanel editable={editable} /> },
          {
            key: "requests",
            label: "Заявки и поставки",
            children: <RequestsPanel editable={editable} canCreate={canCreate} />,
          },
        ]}
      />
      {request && (
        <RequestForm
          seed={request === true ? undefined : request}
          onClose={() => setRequest(undefined)}
          onCreated={() => {
            setRequest(undefined);
            setParams({ tab: "requests" });
          }}
        />
      )}
    </Space>
  );
}
