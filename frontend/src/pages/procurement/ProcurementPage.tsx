import { keys } from "@/api/keys";
import {
  Alert,
  Button,
  Form,
  Input,
  Modal,
  Space,
  Flex,
  Select,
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
import { DeficitPanel } from "./DeficitPanel";
import { ReceiptForm } from "./ReceiptForm";
import { type RequestSeed, editSeed, left } from "./supply";
import { RequestForm } from "./RequestForms";

import { useQuery } from "@tanstack/react-query";
import { apiClient } from "@/api/client";
import type { Deficit } from "@/api/hooks/useProcurement";
function Forecast({
  row,
  confirm,
  busy,
}: {
  row: Request;
  confirm: () => Promise<void>;
  busy: boolean;
}) {
  const [open, set] = useState(false);
  const q = useQuery({
    enabled: open,
    queryKey: keys.procurement.forecast(row.id),
    staleTime: 0,
    queryFn: async () =>
      (await apiClient.get<Deficit[]>("/purchase-requests/" + row.id + "/forecast/")).data,
  });
  return (
    <>
      <Button loading={busy} onClick={() => set(true)}>
        Подтвердить
      </Button>
      {open && (
        <Modal
          open
          title="Подтвердить заявку?"
          okText="Подтвердить"
          cancelText="Назад"
          confirmLoading={busy}
          okButtonProps={{ disabled: !q.data || q.isFetching || q.isError }}
          onCancel={() => set(false)}
          onOk={async () => {
            await confirm();
            set(false);
          }}
        >
          <p>Поставка попадёт в прогноз · {row.expected_on}</p>
          {q.isError
            ? "Ошибка загрузки прогноза"
            : q.isFetching
              ? "Обновление…"
              : q.data?.map((r) => {
                  const items = row.items.filter((x) => x.part === r.part);
                  const sum = items.reduce((a, x) => a.plus(x.quantity), new Decimal(0));
                  return (
                    <div key={r.part}>
                      <strong>
                        {r.article} · {r.name}
                      </strong>
                      <p>
                        Доступно {+r.available} · резерв {+r.reserved} · ожидается {+r.expected} ·
                        дефицит {+r.suggested} · к сроку {+r.deadline_shortage}
                      </p>
                      {items.map((i) => (
                        <div key={i.id}>
                          Заявка {+i.quantity} {i.unit}{" "}
                          {i.quoted_price &&
                            " · " +
                              new Decimal(i.quantity).mul(i.quoted_price).toFixed(2) +
                              " " +
                              i.quoted_currency}
                        </div>
                      ))}
                      {sum.gt(r.suggested) && (
                        <Alert
                          type="warning"
                          message={
                            "Сверх дефицита " +
                            sum.minus(r.suggested).toFixed() +
                            " " +
                            r.unit +
                            ". Проверьте уже заказанное."
                          }
                        />
                      )}
                    </div>
                  );
                })}
        </Modal>
      )}
    </>
  );
}
const REQUEST_LABELS = { draft: "Черновик", confirmed: "Подтверждена", cancelled: "Отменена" };

function RequestsPanel({
  editable,
  canCreate,
  edit,
}: {
  editable: boolean;
  canCreate: boolean;
  edit: (seed: RequestSeed) => void;
}) {
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>();
  const [page, setPage] = useState(1);
  const [params, setParams] = useSearchParams();
  const order = params.get("order") || undefined;
  const requestId = params.get("request") || undefined;
  const list = useProcurementList("/purchase-requests/", {
    page,
    order,
    search,
    id: requestId,
    status,
  });
  const mutation = usePurchaseRequestMutation();
  const [receipt, setReceipt] = useState<Request>();
  const [cancel, setCancel] = useState<Request>();
  const [form] = Form.useForm<{ reason: string }>();
  async function change(action: "confirm" | "cancel", row: Request, reason = "") {
    const id = row.id;
    try {
      await mutation.mutateAsync(
        action === "confirm" ? { action, id, revision: row.updated_at } : { action, id, reason },
      );
      setCancel(undefined);
      form.resetFields();
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error) });
    }
  }
  return (
    <Flex vertical gap="middle">
      <Flex gap="small" wrap>
        <Input.Search
          allowClear
          placeholder="Номер заявки, поставщик, заказ или деталь"
          onSearch={(value) => {
            if (requestId) setParams({ tab: "requests" });
            setSearch(value);
            setPage(1);
          }}
        />
        <Select
          aria-label="Статус заявки"
          placeholder="Все статусы"
          allowClear
          value={status}
          options={Object.entries(REQUEST_LABELS).map(([value, label]) => ({ value, label }))}
          onChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
        />
      </Flex>
      {requestId && (
        <Tag
          closable
          onClose={() => {
            setPage(1);
            setParams({ tab: "requests" });
          }}
        >
          Заявка №{requestId}
        </Tag>
      )}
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
          defaultExpandedRowKeys: requestId ? [parseInt(requestId, 10)] : [],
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
                scroll={{ x: 940 }}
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
                    title: "К приёмке",
                    render: (_, item) =>
                      row.status === "confirmed" ? left(item).toFixed() + " " + item.unit : "—",
                  },
                  {
                    title: "Связанные закупки",
                    render: (_, item) => (
                      <Flex vertical gap="small">
                        {item.receipts.map((receipt) => (
                          <div key={receipt.purchase_id}>
                            <Link to={"/purchases/" + receipt.purchase_id}>
                              №{receipt.purchase_id} · {receipt.document_number || receipt.date}
                            </Link>
                            <div>
                              {receipt.status === "posted"
                                ? "Принято"
                                : receipt.status === "draft"
                                  ? "Черновик"
                                  : "Отменено"}{" "}
                              {formatQuantity(receipt.quantity)} {item.unit}
                            </div>
                            {item.order_id && receipt.status === "posted" && (
                              <Tag color="blue">
                                В резерве {formatQuantity(receipt.reserved)} {item.unit}
                              </Tag>
                            )}
                          </div>
                        ))}
                      </Flex>
                    ),
                  },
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
                    : row.status === "confirmed" &&
                        row.items.some((i) => new Decimal(i.received).gt(0))
                      ? "Частично получена"
                      : REQUEST_LABELS[row.status]}
              </Tag>
            ),
          },
          {
            title: "",
            render: (_, row) => (
              <Space wrap>
                {editable && row.status === "draft" && (
                  <Button onClick={() => edit(editSeed(row))}>Изменить</Button>
                )}
                {editable && row.status === "draft" && (
                  <Forecast
                    row={row}
                    busy={mutation.isPending}
                    confirm={() => change("confirm", row)}
                  />
                )}
                {canCreate &&
                  row.status === "confirmed" &&
                  row.items.some((item) =>
                    new Decimal(item.quantity).minus(item.received).gt(item.drafted),
                  ) && <Button onClick={() => setReceipt(row)}>Оформить приход</Button>}
                {editable && row.status !== "cancelled" && !row.fully_received && (
                  <Button
                    disabled={row.items.some((i) => new Decimal(i.drafted).gt(0))}
                    danger
                    type="link"
                    onClick={() => setCancel(row)}
                  >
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
            onFinish={({ reason }) => change("cancel", cancel, reason)}
          >
            <Alert
              type="warning"
              message="Отмена остановит дальнейшее поступление. Уже проведённые закупки и резервы сохранятся."
            />
            <Form.Item name="reason" label="Причина" rules={[{ required: true, whitespace: true }]}>
              <Input.TextArea maxLength={500} />
            </Form.Item>
          </Form>
        </Modal>
      )}
    </Flex>
  );
}

export function ProcurementPage() {
  const { hasPermission, role } = useAuth();
  const [showImport, setShowImport] = useState<"purchase" | "offer">();
  const [params, setParams] = useSearchParams();
  const [request, setRequest] = useState<RequestSeed | true>();
  const canCreate = hasPermission(PERM_ADD_PURCHASE);
  const editable = hasPermission(PERM_CHANGE_PURCHASE);
  if (!hasPermission(PERM_VIEW_PURCHASE) || !hasPermission(PERM_VIEW_COST)) {
    return <Alert type="error" message="Недостаточно прав для просмотра снабжения" />;
  }
  const active = params.get("tab") ?? "deficit";
  return (
    <Flex vertical gap="middle">
      <Space wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Снабжение
        </Typography.Title>
        {role === "admin" && (
          <Button onClick={() => setShowImport("purchase")}>Импорт документов</Button>
        )}
        {showImport && (
          <DocumentImportDialog initialKind={showImport} close={() => setShowImport(undefined)} />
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
          {
            key: "offers",
            label: "Предложения",
            children: (
              <OffersPanel
                editable={editable}
                order={canCreate ? setRequest : undefined}
                importOffers={role === "admin" ? () => setShowImport("offer") : undefined}
              />
            ),
          },
          {
            key: "requests",
            label: "Заявки и поставки",
            children: <RequestsPanel edit={setRequest} editable={editable} canCreate={canCreate} />,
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
    </Flex>
  );
}
