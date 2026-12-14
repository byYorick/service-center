import { IssueQueue } from "./IssueQueue";
import { useRestoreOrders } from "./useRestoreOrders";
import {
  Alert,
  Button,
  Card,
  Form,
  Grid,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Typography,
} from "antd";
import { notification, modal } from "@/shared/feedback";
import { PaymentReview } from "./PaymentReview";
import { useIssueBatch } from "./useIssueBatch";
import Decimal from "decimal.js";
import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import {
  fetchClosureDocumentTarget,
  offerDocumentPrint,
  useOpenDocument,
} from "@/api/hooks/useDocuments";
import { useBulkTransitionOrders, useOrders } from "@/api/hooks/useOrders";
import type { PaymentMethod } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { EntitySelect } from "@/components/EntitySelect";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { PAYMENT_METHOD_OPTIONS } from "@/shared/labels";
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

  const page = Math.max(1, Number.parseInt(searchParams.get("page") ?? "1", 10) || 1);
  function setPage(value: number) {
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value === 1) next.delete("page");
        else next.set("page", String(value));
        return next;
      },
      { replace: true },
    );
  }
  const wide = Grid.useBreakpoint().lg;
  const [payForm] = Form.useForm<PayFormValues>();

  const listQuery = useOrders({
    status: "ready",
    page,
    page_size: 50,
    ordering: "promised_at,number",
    search: search || undefined,
    client: clientId && Number.isFinite(clientId) ? clientId : undefined,
  });
  useRestoreOrders(listQuery.isSuccess);
  const bulkTransition = useBulkTransitionOrders();

  const openDocument = useOpenDocument();

  const rows = listQuery.data?.results ?? [];
  const {
    selectedKeys,
    setSelectedKeys,
    selectedOrders,
    comment,
    setComment,
    issuedWithDebt,
    setIssuedWithDebt,
    payOpen,
    setPayOpen,
    results,
    setResults,
    busy,
    pendingReview,
    confirmReview,
    checked,
    paySelected,
  } = useIssueBatch(rows, JSON.stringify([page, clientId, search]), async () => {
    const result = await listQuery.refetch();
    return result.isSuccess ? result.data.results : undefined;
  });
  const blocked = busy || !listQuery.isSuccess || listQuery.isFetching;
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
  const hasNegativeBalance = selectedOrders.some((row) => new Decimal(row.debt).lt(0));
  const canConfirmIssue =
    !hasNegativeBalance &&
    !pendingReview &&
    !blocked &&
    selectedOrders.length > 0 &&
    (!hasSelectedDebt || (canIssueWithDebt && issuedWithDebt && Boolean(comment.trim())));

  const setClient = (value: number | null) => {
    setSelectedKeys([]);
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("page");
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
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        next.delete("page");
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
        message: "Сначала погасите долг или отметьте выдачу с долгом",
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
        expected: Object.fromEntries(
          selectedOrders.map(({ id, status, total, debt, client }) => [
            id,
            { status, total, debt, client },
          ]),
        ),
        to_status: "issued",
        comment: comment.trim() || undefined,
        issued_with_debt: issuedWithDebt || undefined,
      });
      const ok = result.succeeded.length;
      const fail = result.failed.length;
      setResults(
        selectedOrders.map((row) => {
          const failure = result.failed.find((f) => f.id === row.id);
          return (
            row.number +
            " · " +
            (result.succeeded.includes(row.id) ? "Выдан" : (failure?.detail ?? "Нужна сверка"))
          );
        }),
      );
      notification[fail ? "warning" : "success"]({
        message: `Выдано заказов: ${ok}, ошибок: ${fail}`,
      });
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
      setResults(selectedOrders.map((row) => row.number + " · Проверьте статус выдачи"));
      setSelectedKeys([]);
      await listQuery.refetch();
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
          <div style={{ width: wide ? 280 : "100%", flex: 1 }}>
            <Typography.Text type="secondary" style={{ display: "block", marginBottom: 4 }}>
              Клиент
            </Typography.Text>
            <EntitySelect
              entity="client"
              disabled={busy}
              value={clientId && Number.isFinite(clientId) ? clientId : null}
              onChange={setClient}
              placeholder="Все клиенты или выберите"
            />
          </div>
          <div style={{ width: wide ? 280 : "100%", flex: 1 }}>
            <Typography.Text type="secondary" style={{ display: "block", marginBottom: 4 }}>
              Поиск
            </Typography.Text>
            <Input.Search
              allowClear
              disabled={busy}
              placeholder="Номер, телефон, S/N, штрихкод"
              defaultValue={search}
              onSearch={setSearch}
              data-scan-target
            />
          </div>
        </Space>
      </Card>

      {results.length > 0 && (
        <Alert
          type="info"
          message="Результаты операции"
          description={results.map((line) => (
            <div key={line}>{line}</div>
          ))}
          closable
          onClose={() => setResults([])}
        />
      )}
      {hasNegativeBalance && (
        <Alert
          showIcon
          type="error"
          message="У выбранного заказа отрицательный остаток. Проверьте скидки и возвраты перед выдачей."
        />
      )}
      {pendingReview && (
        <PaymentReview
          key={pendingReview.id}
          row={pendingReview}
          confirm={async () => {
            const result = await listQuery.refetch();
            if (result.isSuccess) confirmReview(pendingReview.id);
          }}
        />
      )}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: wide ? "minmax(0, 1fr) minmax(280px, 340px)" : "minmax(0,1fr)",
          gap: 16,
          alignItems: "start",
        }}
      >
        <IssueQueue
          listQuery={listQuery}
          selectedKeys={selectedKeys}
          setSelectedKeys={setSelectedKeys}
          page={page}
          setPage={setPage}
          blocked={blocked}
          clientId={clientId}
          wide={Boolean(wide)}
        />
        <Card
          size="small"
          title="Выдача"
          id="issue-review"
          style={{
            position: wide ? "sticky" : undefined,
            top: wide ? 16 : undefined,
            marginBottom: wide || !selectedOrders.length ? 0 : 96,
          }}
          actions={[
            <Space
              key="actions"
              direction="vertical"
              style={{ width: "100%", padding: "0 12px 8px" }}
            >
              {canPay && hasSelectedDebt ? (
                <Button
                  block
                  disabled={blocked || Boolean(pendingReview)}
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
                loading={busy && !payOpen}
                onClick={() => void checked(issueSelected)}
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
                {selectedOrders.map((row) => (
                  <span key={row.id}>
                    {row.number} · {row.client_name} · долг {formatMoney(row.debt)}
                    <br />
                  </span>
                ))}
              </Typography.Paragraph>
            ) : (
              <Alert type="info" showIcon message="Отметьте заказы в таблице" />
            )}

            {hasSelectedDebt ? (
              <Alert
                type="warning"
                showIcon
                message={`Долг по ${selectedWithDebt.length} заказ(ам)`}
                description="Погасите долг. Выдачу с долгом может разрешить администратор."
              />
            ) : null}

            {canIssueWithDebt ? (
              <Space direction="vertical" size="small" style={{ width: "100%" }}>
                <Space>
                  <Switch
                    aria-label="Выдать с долгом"
                    checked={issuedWithDebt}
                    onChange={(value) => {
                      setIssuedWithDebt(value);
                      setComment("");
                    }}
                    disabled={blocked || !hasSelectedDebt}
                  />
                  <span>Выдать с долгом</span>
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
                disabled={busy}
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

      {!wide && selectedOrders.length > 0 && (
        <Card size="small" style={{ position: "fixed", bottom: 0, left: 8, right: 8, zIndex: 10 }}>
          <Button block onClick={() => document.getElementById("issue-review")?.scrollIntoView()}>
            Проверить ({selectedOrders.length}) · долг {formatMoney(selectedDebt)}
          </Button>
        </Card>
      )}
      <Modal
        title="Оплатить долг выбранных"
        open={payOpen}
        maskClosable={!busy}
        closable={!busy}
        cancelButtonProps={{ disabled: busy }}
        onCancel={() => {
          setPayOpen(false);
          payForm.resetFields();
        }}
        onOk={() => payForm.submit()}
        confirmLoading={busy}
        okButtonProps={{ disabled: blocked }}
        destroyOnHidden
        okText="Принять оплату"
        cancelText="Отмена"
      >
        <Typography.Paragraph type="secondary">
          Будет принята финальная оплата по каждому выбранному заказу с долгом. Итого:{" "}
          <Typography.Text strong>{formatMoney(selectedDebt)}</Typography.Text>. Сверх суммы сервер
          отклонит.
        </Typography.Paragraph>
        <Form<PayFormValues>
          form={payForm}
          layout="vertical"
          initialValues={{ method: "cash" }}
          onFinish={(values) => paySelected(values.method)}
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
