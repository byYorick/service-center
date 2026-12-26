import { ReadyMessages } from "./ClientMessage";
import { OrderLink } from "./OrderLink";
import { useIssueDetails } from "./useIssueDetails";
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
import { isRequestRejected, getApiErrorDetail } from "@/api/errors";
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
  const { details, canIssue, verify, mismatch } = useIssueDetails(selectedOrders);
  const canConfirmIssue =
    canIssue &&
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
      if (!(await verify())) {
        setIssuedWithDebt(false);
        setComment("");
        await listQuery.refetch();
        notification.warning({ message: "Данные изменились. Проверьте выбор заново." });
        return;
      }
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
            (result.succeeded.includes(row.id)
              ? "Выдан"
              : failure
                ? "Отклонён · " + failure.detail
                : "Нужна сверка")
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
      setResults(
        selectedOrders.map(
          (row) =>
            row.number + (isRequestRejected(error) ? " · Отклонён" : " · Проверьте статус выдачи"),
        ),
      );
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
    <div className="repair-page">
      <OrdersTabs />
      <header className="repair-title">
        <Typography.Title level={3}>Выдача оборудования</Typography.Title>
        <span>Отметьте готовые заказы, сверьте оплату и подтвердите выдачу.</span>
      </header>
      <div className="repair-box issue-search">
        <div>
          <label htmlFor="issue-search">Поиск заказа</label>
          <Input.Search
            id="issue-search"
            allowClear
            disabled={busy}
            placeholder="Номер, телефон, S/N, штрихкод"
            defaultValue={search}
            onSearch={setSearch}
            data-scan-target
          />
        </div>
        <div>
          <label htmlFor="issue-client">Клиент</label>
          <EntitySelect
            id="issue-client"
            entity="client"
            disabled={busy}
            value={clientId && Number.isFinite(clientId) ? clientId : null}
            onChange={setClient}
            placeholder="Все клиенты"
          />
        </div>
      </div>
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
      <div className="issue-layout">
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
        <Card size="small" title="Проверка выдачи" id="issue-review" className="issue-review">
          {selectedOrders.length === 0 ? (
            <div className="repair-empty">
              Выберите заказ в очереди. Здесь появятся данные клиента и сумма к оплате.
            </div>
          ) : (
            <Space direction="vertical" style={{ width: "100%" }} size="middle">
              {mismatch && (
                <Alert
                  type="warning"
                  message="Карточка и очередь различаются"
                  action={
                    <Button onClick={() => void listQuery.refetch()}>Обновить очередь</Button>
                  }
                />
              )}
              <ul className="issue-selection">
                {selectedOrders.map((row, index) => (
                  <li key={row.id}>
                    <div className="repair-between">
                      <OrderLink to={"/orders/" + row.id + "?tab=handover"}>{row.number}</OrderLink>
                      <span>{formatMoney(row.total)}</span>
                    </div>
                    {row.client_name}
                    <span className="repair-empty">{row.device_label}</span>
                    {details[index].isError ? (
                      <Button onClick={() => void details[index].refetch()}>
                        Повторить сверку
                      </Button>
                    ) : details[index].data ? (
                      <div>
                        Серийный номер · {details[index].data.device_serial_number || "Не указан"}
                        <br />
                        Комплектность · {details[index].data.completeness || "Не указана"}
                        {details[index].data.navigation.blocked.issued && (
                          <div>
                            <OrderLink to={"/orders/" + row.id + "?tab=handover"}>
                              {details[index].data.navigation.blocked.issued}
                            </OrderLink>
                          </div>
                        )}
                      </div>
                    ) : (
                      "Сверяем аппарат…"
                    )}
                    {row.debt === "0.00" && <span>Долга нет</span>}
                    {isPositiveMoney(row.debt) && (
                      <span className="issue-debt">К оплате {formatMoney(row.debt)}</span>
                    )}
                  </li>
                ))}
              </ul>
              <ReadyMessages
                orders={selectedOrders}
                checked={checked}
                disabled={blocked || hasNegativeBalance || !!pendingReview}
              />
              {new Set(selectedOrders.map((row) => row.client)).size > 1 && (
                <Alert
                  type="warning"
                  showIcon
                  message="Выбраны заказы разных клиентов. Проверьте получателей."
                />
              )}
              <dl className="repair-money">
                <div>
                  <dt>Выбрано заказов</dt>
                  <dd>{selectedOrders.length}</dd>
                </div>
                <div>
                  <dt>Итого</dt>
                  <dd>{formatMoney(selectedTotal)}</dd>
                </div>
                <div className="repair-due" data-settled={!hasSelectedDebt && !hasNegativeBalance}>
                  <dt>
                    {hasNegativeBalance
                      ? "Проверьте расчёты"
                      : hasSelectedDebt
                        ? "К оплате"
                        : "Долга нет"}
                  </dt>
                  <dd>{hasNegativeBalance ? "—" : formatMoney(selectedDebt)}</dd>
                </div>
              </dl>
              {hasSelectedDebt && canPay && (
                <Button
                  type={issuedWithDebt ? "default" : "primary"}
                  block
                  disabled={blocked || Boolean(pendingReview)}
                  onClick={() => {
                    payForm.setFieldsValue({ method: "cash" });
                    setPayOpen(true);
                  }}
                >
                  Оплатить долг ({formatMoney(selectedDebt)})
                </Button>
              )}
              {hasSelectedDebt && !canPay && (
                <Alert type="warning" message="Перед выдачей попросите кассира принять оплату." />
              )}
              {hasSelectedDebt && canIssueWithDebt && (
                <Space>
                  <Switch
                    aria-label="Выдать с долгом"
                    checked={issuedWithDebt}
                    disabled={blocked}
                    onChange={(value) => {
                      setIssuedWithDebt(value);
                      setComment("");
                    }}
                  />
                  Выдать с долгом
                </Space>
              )}
              <div className="issue-comment">
                <label htmlFor="issue-comment">
                  {issuedWithDebt ? "Причина выдачи с долгом" : "Комментарий"}
                </label>
                <Input.TextArea
                  id="issue-comment"
                  rows={2}
                  placeholder={issuedWithDebt ? "Обязателен при выдаче с долгом" : "Необязательно"}
                  disabled={busy}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                />
              </div>
              {selectedOrders.length > 1 && (
                <span className="repair-empty">
                  Каждый заказ проверяется отдельно. Если возникнет ошибка, остальные заказы могут
                  быть выданы.
                </span>
              )}
              <Button
                type="primary"
                block
                disabled={!canConfirmIssue}
                loading={busy && !payOpen}
                onClick={() => void checked(issueSelected)}
              >
                Выдать ({selectedOrders.length})
              </Button>
            </Space>
          )}
        </Card>
      </div>

      {!wide && selectedOrders.length > 0 && (
        <Card
          size="small"
          style={{
            position: "fixed",
            bottom: "var(--mobile-nav-height, 0px)",
            left: 8,
            right: 8,
            zIndex: 10,
          }}
        >
          <Button block onClick={() => document.getElementById("issue-review")?.scrollIntoView()}>
            Проверить ({selectedOrders.length}) · к оплате {formatMoney(selectedDebt)}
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
          К оплате по выбранным заказам{" "}
          <Typography.Text strong>{formatMoney(selectedDebt)}</Typography.Text>. Каждый платёж будет
          записан отдельно.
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
    </div>
  );
}
