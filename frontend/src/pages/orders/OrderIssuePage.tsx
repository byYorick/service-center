import {
  Alert,
  Button,
  Card,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
} from "antd";
import { notification, modal } from "@/shared/feedback";
import type { Key } from "react";
import dayjs from "dayjs";
import Decimal from "decimal.js";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  fetchClosureDocumentTarget,
  offerDocumentPrint,
  useOpenDocument,
} from "@/api/hooks/useDocuments";
import { useBulkTransitionOrders, useOrders } from "@/api/hooks/useOrders";
import { usePayAnyOrder } from "@/api/hooks/usePayments";
import type { OrderListItem, PaymentMethod } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { applyApiFieldErrors } from "@/shared/form";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { ORDER_URGENCY_LABELS, PAYMENT_METHOD_OPTIONS } from "@/shared/labels";
import { PERM_CLOSE_ORDER_WITH_DEBT, canIssueOrders, canPayOrder } from "@/shared/permissions";
import { OrdersTabs } from "./OrdersTabs";

type PayFormValues = {
  method: PaymentMethod;
};

function sumMoney(values: string[]): string {
  return values
    .reduce((acc, value) => acc.plus(new Decimal(value || "0")), new Decimal(0))
    .toFixed(2);
}

/**
 * Окно выдачи: очередь готовых заказов + оплата долга + пакетная выдача (BR-16/17).
 */
export function OrderIssuePage() {
  const { role, permissions, hasPermission } = useAuth();
  const canBulkIssue = canIssueOrders(role, permissions);
  const canIssueWithDebt = hasPermission(PERM_CLOSE_ORDER_WITH_DEBT);
  const canPay = canPayOrder(role, permissions);
  const [searchParams, setSearchParams] = useSearchParams();
  const clientParam = searchParams.get("client");
  const clientId = clientParam ? Number.parseInt(clientParam, 10) : null;
  const search = searchParams.get("search") ?? "";

  const [page, setPage] = useState(1);
  const [selectedKeys, setSelectedKeys] = useState<Key[]>([]);
  const [comment, setComment] = useState("");
  const [issuedWithDebt, setIssuedWithDebt] = useState(false);
  const [payOpen, setPayOpen] = useState(false);
  const [payForm] = Form.useForm<PayFormValues>();

  const listQuery = useOrders({
    status: "ready",
    page,
    page_size: 50,
    ordering: "promised_at,number",
    search: search || undefined,
    client: clientId && Number.isFinite(clientId) ? clientId : undefined,
  });
  const bulkTransition = useBulkTransitionOrders();
  const payAny = usePayAnyOrder();
  const openDocument = useOpenDocument();

  const rows = listQuery.data?.results ?? [];
  const selectedOrders = useMemo(() => {
    const source = listQuery.data?.results ?? [];
    const idSet = new Set(selectedKeys.map(Number));
    return source.filter((row) => idSet.has(row.id));
  }, [listQuery.data?.results, selectedKeys]);

  const selectedTotal = useMemo(
    () => sumMoney(selectedOrders.map((row) => row.total)),
    [selectedOrders],
  );
  const selectedWithDebt = useMemo(
    () => selectedOrders.filter((row) => isPositiveMoney(row.debt)),
    [selectedOrders],
  );
  const selectedDebt = useMemo(
    () => sumMoney(selectedWithDebt.map((row) => row.debt)),
    [selectedWithDebt],
  );
  const hasSelectedDebt = selectedWithDebt.length > 0;
  const canConfirmIssue =
    selectedOrders.length > 0 &&
    (!hasSelectedDebt || (canIssueWithDebt && issuedWithDebt && Boolean(comment.trim())));

  const setClient = (value: number | null) => {
    setSelectedKeys([]);
    setPage(1);
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value != null) {
          next.set("client", String(value));
        } else {
          next.delete("client");
        }
        return next;
      },
      { replace: true },
    );
  };

  const setSearch = (value: string) => {
    setSelectedKeys([]);
    setPage(1);
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        const trimmed = value.trim();
        if (trimmed) {
          next.set("search", trimmed);
        } else {
          next.delete("search");
        }
        return next;
      },
      { replace: true },
    );
  };

  const issueSelected = async () => {
    if (selectedOrders.length === 0) {
      notification.error({ message: "Выберите заказы для выдачи" });
      return;
    }
    if (hasSelectedDebt && !(canIssueWithDebt && issuedWithDebt)) {
      notification.error({
        message: "Сначала погасите долг или отметьте выдачу с долгом (BR-17)",
      });
      return;
    }
    if (issuedWithDebt && !comment.trim()) {
      notification.error({ message: "При выдаче с долгом укажите комментарий" });
      return;
    }
    try {
      const result = await bulkTransition.mutateAsync({
        order_ids: selectedOrders.map((row) => row.id),
        to_status: "issued",
        comment: comment.trim() || undefined,
        issued_with_debt: issuedWithDebt || undefined,
      });
      const ok = result.succeeded.length;
      const fail = result.failed.length;
      if (fail === 0) {
        notification.success({ message: `Выдано заказов: ${ok}` });
      } else {
        notification.warning({
          message: `Выдано: ${ok}, ошибок: ${fail}`,
          description: result.failed
            .slice(0, 5)
            .map((row) => `#${row.id}: ${row.detail}`)
            .join("\n"),
          duration: 8,
        });
      }
      setSelectedKeys([]);
      setPage(1);
      setComment("");
      setIssuedWithDebt(false);
      const documents = await Promise.allSettled(result.succeeded.map(fetchClosureDocumentTarget));
      const targets = documents.flatMap((document) =>
        document.status === "fulfilled" && document.value ? [document.value] : [],
      );
      if (documents.some((document) => document.status === "rejected")) {
        notification.warning({ message: "Не удалось получить документы для части заказов" });
      }
      if (targets.length === 1) {
        offerDocumentPrint(openDocument.mutateAsync, targets[0]);
      } else if (targets.length > 1) {
        modal.confirm({
          title: "Печать документов",
          content: `Открыть документы для ${targets.length} выданных заказов?`,
          okText: "Открыть PDF",
          cancelText: "Позже",
          onOk: async () => {
            const results = await Promise.allSettled(
              targets.map((target) => openDocument.mutateAsync(target)),
            );
            if (results.some((result) => result.status === "rejected")) {
              notification.error({ message: "Не удалось открыть часть документов" });
            }
          },
        });
      }
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось выполнить выдачу"),
      });
    }
  };

  if (!canBulkIssue) {
    return (
      <Space direction="vertical" size="large" style={{ width: "100%" }}>
        <OrdersTabs />
        <Alert type="error" showIcon message="Недостаточно прав для выдачи заказов" />
      </Space>
    );
  }

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <OrdersTabs />
      <div>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Окно выдачи
        </Typography.Title>
        <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
          Найдите клиента или номер заказа, при необходимости примите оплату, затем выдайте пакетом.
        </Typography.Paragraph>
      </div>

      <Card size="small">
        <Space wrap style={{ width: "100%" }} size="middle">
          <div style={{ minWidth: 280, flex: 1 }}>
            <Typography.Text type="secondary" style={{ display: "block", marginBottom: 4 }}>
              Клиент
            </Typography.Text>
            <EntitySelect
              entity="client"
              value={clientId && Number.isFinite(clientId) ? clientId : null}
              onChange={setClient}
              placeholder="Все клиенты или выберите"
            />
          </div>
          <div style={{ minWidth: 280, flex: 1 }}>
            <Typography.Text type="secondary" style={{ display: "block", marginBottom: 4 }}>
              Поиск
            </Typography.Text>
            <Input.Search
              allowClear
              placeholder="Номер, телефон, S/N, штрихкод"
              defaultValue={search}
              onSearch={setSearch}
              data-scan-target
            />
          </div>
        </Space>
      </Card>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1fr) minmax(280px, 340px)",
          gap: 16,
          alignItems: "start",
        }}
      >
        <Card size="small" title={`Готовы к выдаче · ${listQuery.data?.count ?? rows.length}`}>
          <Table<OrderListItem>
            rowKey="id"
            size="small"
            loading={listQuery.isLoading || listQuery.isFetching}
            dataSource={rows}
            pagination={{
              current: page,
              pageSize: 50,
              total: listQuery.data?.count ?? 0,
              showSizeChanger: false,
              onChange: (nextPage) => {
                setSelectedKeys([]);
                setPage(nextPage);
              },
            }}
            locale={{
              emptyText: clientId
                ? "У клиента нет готовых заказов"
                : "Нет готовых к выдаче заказов",
            }}
            rowSelection={{
              selectedRowKeys: selectedKeys,
              onChange: (keys) => setSelectedKeys(keys),
            }}
            columns={[
              {
                title: "Номер",
                dataIndex: "number",
                render: (number: string, record) => (
                  <Link to={`/orders/${record.id}`}>{number}</Link>
                ),
              },
              {
                title: "Клиент",
                dataIndex: "client_name",
              },
              {
                title: "Оборудование",
                dataIndex: "device_label",
              },
              {
                title: "Срок",
                dataIndex: "promised_at",
                render: (value: string | null, record) => {
                  if (!value) {
                    return "—";
                  }
                  return (
                    <Typography.Text type={record.is_overdue ? "danger" : undefined}>
                      {dayjs(value).format("DD.MM.YYYY HH:mm")}
                    </Typography.Text>
                  );
                },
              },
              {
                title: "",
                dataIndex: "urgency",
                width: 100,
                render: (urgency: OrderListItem["urgency"], record) => (
                  <Space size={4} wrap>
                    {urgency === "urgent" ? (
                      <Tag color="magenta">{ORDER_URGENCY_LABELS.urgent}</Tag>
                    ) : null}
                    {record.is_overdue ? <Tag color="error">Просрочен</Tag> : null}
                  </Space>
                ),
              },
              {
                title: "Сумма",
                dataIndex: "total",
                align: "right",
                render: (total: string) => formatMoney(total),
              },
              {
                title: "Долг",
                dataIndex: "debt",
                align: "right",
                render: (debt: string) => (
                  <Typography.Text type={isPositiveMoney(debt) ? "danger" : undefined}>
                    {formatMoney(debt)}
                  </Typography.Text>
                ),
              },
            ]}
          />
        </Card>

        <Card
          size="small"
          title="Выдача"
          style={{ position: "sticky", top: 16 }}
          actions={[
            <Space
              key="actions"
              direction="vertical"
              style={{ width: "100%", padding: "0 12px 8px" }}
            >
              {canPay && hasSelectedDebt ? (
                <Button
                  block
                  loading={payAny.isPending}
                  onClick={() => {
                    payForm.setFieldsValue({ method: "cash" });
                    setPayOpen(true);
                  }}
                >
                  Оплатить долг ({formatMoney(selectedDebt)})
                </Button>
              ) : null}
              <Button
                type="primary"
                block
                disabled={!canConfirmIssue}
                loading={bulkTransition.isPending}
                onClick={() => void issueSelected()}
              >
                Выдать{selectedOrders.length > 0 ? ` (${selectedOrders.length})` : ""}
              </Button>
            </Space>,
          ]}
        >
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <div>
              <Typography.Text type="secondary">Выбрано</Typography.Text>
              <Typography.Title level={4} style={{ margin: "4px 0 0" }}>
                {selectedOrders.length} заказ(ов)
              </Typography.Title>
              <Space direction="vertical" size={0}>
                <Typography.Text>
                  Сумма:{" "}
                  <Typography.Text strong>
                    {selectedOrders.length > 0 ? formatMoney(selectedTotal) : "—"}
                  </Typography.Text>
                </Typography.Text>
                <Typography.Text>
                  Долг:{" "}
                  <Typography.Text strong type={hasSelectedDebt ? "danger" : undefined}>
                    {selectedOrders.length > 0 ? formatMoney(selectedDebt) : "—"}
                  </Typography.Text>
                </Typography.Text>
              </Space>
            </div>

            {selectedOrders.length > 0 ? (
              <Typography.Paragraph type="secondary" style={{ marginBottom: 0, fontSize: 12 }}>
                {selectedOrders.map((row) => row.number).join(", ")}
              </Typography.Paragraph>
            ) : (
              <Alert type="info" showIcon message="Отметьте заказы в таблице слева" />
            )}

            {hasSelectedDebt ? (
              <Alert
                type="warning"
                showIcon
                message={`Долг по ${selectedWithDebt.length} заказ(ам)`}
                description="Обычная выдача заблокирована (BR-17). Погасите долг или выдайте с долгом (admin)."
              />
            ) : null}

            {canIssueWithDebt ? (
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <Space>
                  <Switch
                    checked={issuedWithDebt}
                    onChange={setIssuedWithDebt}
                    disabled={!hasSelectedDebt}
                  />
                  <span>Выдать с долгом (BR-17)</span>
                </Space>
                {issuedWithDebt ? (
                  <Alert
                    type="warning"
                    showIcon
                    message="Комментарий обязателен. Обычная выдача при долге блокируется на сервере."
                  />
                ) : null}
              </Space>
            ) : null}

            <div>
              <Typography.Text type="secondary" style={{ display: "block", marginBottom: 4 }}>
                Комментарий
              </Typography.Text>
              <Input.TextArea
                rows={3}
                placeholder={issuedWithDebt ? "Обязателен при выдаче с долгом" : "Необязательно"}
                value={comment}
                onChange={(e) => setComment(e.target.value)}
              />
            </div>

            {selectedOrders.length > 0 ? (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                Долг и открытые подмены проверяются сервером по каждому заказу. Часть может
                выдаться, часть — с ошибкой.
              </Typography.Text>
            ) : null}
          </Space>
        </Card>
      </div>

      <Modal
        title="Оплатить долг выбранных"
        open={payOpen}
        onCancel={() => {
          setPayOpen(false);
          payForm.resetFields();
        }}
        onOk={() => payForm.submit()}
        confirmLoading={payAny.isPending}
        destroyOnHidden
        okText="Принять оплату"
        cancelText="Отмена"
      >
        <Typography.Paragraph type="secondary">
          Будет принята финальная оплата по каждому выбранному заказу с долгом. Итого:{" "}
          <Typography.Text strong>{formatMoney(selectedDebt)}</Typography.Text>. Сверх суммы сервер
          отклонит (BR-31).
        </Typography.Paragraph>
        <Form<PayFormValues>
          form={payForm}
          layout="vertical"
          initialValues={{ method: "cash" }}
          onFinish={async (values) => {
            try {
              for (const order of selectedWithDebt) {
                await payAny.mutateAsync({
                  orderId: order.id,
                  amount: order.debt,
                  method: values.method,
                  kind: "final",
                  comment: "Оплата при выдаче",
                });
              }
              notification.success({
                message:
                  selectedWithDebt.length === 1
                    ? "Оплата принята"
                    : `Оплачено заказов: ${selectedWithDebt.length}`,
              });
              setPayOpen(false);
              payForm.resetFields();
              setIssuedWithDebt(false);
            } catch (error) {
              applyApiFieldErrors(payForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось принять оплату"),
              });
            }
          }}
        >
          <Form.Item
            name="method"
            label="Способ"
            rules={[{ required: true, message: "Выберите способ" }]}
          >
            <Select options={PAYMENT_METHOD_OPTIONS} />
          </Form.Item>
          <Typography.Paragraph type="secondary" style={{ marginBottom: 0, fontSize: 12 }}>
            {selectedWithDebt.map((row) => `${row.number}: ${formatMoney(row.debt)}`).join(" · ")}
          </Typography.Paragraph>
        </Form>
      </Modal>
    </Space>
  );
}
