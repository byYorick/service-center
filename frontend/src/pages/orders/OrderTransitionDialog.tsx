import { offerDocumentPrint } from "@/components/PrintDocumentButton";
import { Alert, Descriptions, Input, Modal, Space, Switch, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { useState, useRef } from "react";
import { getApiErrorDetail, isApiConflict } from "@/api/errors";
import { resolveClosureDocumentTarget, useOpenDocument } from "@/api/hooks/useDocuments";
import { useOrderLoaners, usePendingLoanerWarning } from "@/api/hooks/useLoaners";
import { useOrder, useTransitionOrder } from "@/api/hooks/useOrders";
import type { OrderStatus, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { ORDER_STATUS_LABELS } from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { PERM_CLOSE_ORDER_WITH_DEBT } from "@/shared/permissions";

export function OrderTransitionDialog({
  order,
  transitionTarget,
  setTransitionTarget,
  showLoaners,
  onTransition,
}: {
  order: RepairOrder;
  transitionTarget: OrderStatus;
  setTransitionTarget: (s: OrderStatus | null) => void;
  showLoaners: () => void;
  onTransition: (key: OrderStatus) => void;
}) {
  const { hasPermission } = useAuth();
  const canIssueWithDebt = hasPermission(PERM_CLOSE_ORDER_WITH_DEBT);
  const loanersQuery = useOrderLoaners(order.id);
  const { hasPending: hasPendingLoaner, pendingCount: pendingLoanerCount } =
    usePendingLoanerWarning(order.id);
  const latestOrder = useOrder(order.id);
  const saving = useRef(false);
  const [checking, setChecking] = useState(false);
  const transition = useTransitionOrder();
  const openDocument = useOpenDocument();
  const [transitionComment, setTransitionComment] = useState("");
  const [issuedWithDebt, setIssuedWithDebt] = useState(false);
  const reasonRequired = transitionTarget === "declined" || transitionTarget === "irreparable";
  return (
    <Modal
      title={transitionTarget === "issued" ? "Выдать оборудование?" : "Изменить статус заказа?"}
      open={Boolean(transitionTarget)}
      onCancel={() => {
        if (saving.current) return;
        setTransitionTarget(null);
        setIssuedWithDebt(false);
      }}
      confirmLoading={checking || transition.isPending}
      closable={!checking}
      maskClosable={!checking}
      cancelButtonProps={{ disabled: checking }}
      okText={
        transitionTarget === "issued"
          ? issuedWithDebt
            ? "Выдать с долгом"
            : "Подтвердить выдачу"
          : "Выполнить"
      }
      cancelText="Отмена"
      okButtonProps={{
        disabled:
          (reasonRequired && !transitionComment.trim()) ||
          (transitionTarget === "issued" && hasPendingLoaner) ||
          (transitionTarget === "issued" &&
            isPositiveMoney(order.debt) &&
            !(canIssueWithDebt && issuedWithDebt && transitionComment.trim())),
      }}
      onOk={async () => {
        if (saving.current || !transitionTarget) {
          return;
        }
        if (transitionTarget === "issued" && hasPendingLoaner) {
          notification.error({
            message: "Сначала разрешите выдачу подмены",
          });
          return;
        }
        const issuingWithDebt =
          transitionTarget === "issued" &&
          isPositiveMoney(order.debt) &&
          canIssueWithDebt &&
          issuedWithDebt;
        if (issuingWithDebt && !transitionComment.trim()) {
          notification.error({ message: "При выдаче с долгом нужен комментарий" });
          return;
        }
        try {
          saving.current = true;
          setChecking(true);
          if (transitionTarget === "issued") {
            const current = await latestOrder.refetch({ throwOnError: true });
            if (
              current.data?.debt !== order.debt ||
              current.data.total !== order.total ||
              current.data?.client !== order.client ||
              current.data?.status !== order.status
            ) {
              notification.warning({
                message: "Данные заказа изменились. Подтвердите выдачу заново.",
              });
              setTransitionTarget(null);
              return;
            }
          }
          const result = await transition.mutateAsync({
            id: order.id,
            to_status: transitionTarget,
            expected: {
              status: order.status,
              client: order.client,
              total: order.total,
              debt: order.debt,
            },
            comment: transitionComment,
            issued_with_debt: issuingWithDebt,
          });
          notification.success({ message: "Статус изменён" });
          onTransition(transitionTarget);
          setTransitionTarget(null);
          setIssuedWithDebt(false);
          if (transitionTarget === "issued") {
            const target = resolveClosureDocumentTarget({
              closureType: result.closure_type,
              orderId: order.id,
              loanerIssues: loanersQuery.data,
            });
            if (target) {
              offerDocumentPrint((args) => openDocument.mutateAsync(args), target);
            }
          }
        } catch (error) {
          if (isApiConflict(error)) {
            setTransitionTarget(null);
            void latestOrder.refetch();
          }
          notification.error({
            message: getApiErrorDetail(error, "Не удалось сменить статус"),
          });
        } finally {
          saving.current = false;
          setChecking(false);
        }
      }}
    >
      <Typography.Paragraph>
        <strong>Заказ {order.number}</strong> · {order.client_name}
        <br />
        {order.device_label}
      </Typography.Paragraph>
      {transitionTarget === "issued" ? (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          {hasPendingLoaner ? (
            <Alert
              type="error"
              showIcon
              message={`Незакрытая подмена (${pendingLoanerCount})`}
              description={
                <Space direction="vertical" size="small">
                  <Typography.Text>
                    Заказ нельзя выдать, пока открыта выдача подмены.
                  </Typography.Text>
                  <Typography.Link
                    href="#order-loaners"
                    onClick={() => {
                      showLoaners();
                      setTransitionTarget(null);
                      setIssuedWithDebt(false);
                    }}
                  >
                    Перейти к блоку «Подмена»
                  </Typography.Link>
                </Space>
              }
            />
          ) : null}
          <Descriptions column={1} size="small">
            <Descriptions.Item label="Комплектность">
              {order.completeness || "Не указана"}
            </Descriptions.Item>
            <Descriptions.Item label="Итого">{formatMoney(order.total)}</Descriptions.Item>
            <Descriptions.Item label="Долг по заказу">
              <Typography.Text type={isPositiveMoney(order.debt) ? "danger" : undefined} strong>
                {formatMoney(order.debt)}
              </Typography.Text>
            </Descriptions.Item>
            <Descriptions.Item label="Оплачено">{formatMoney(order.paid)}</Descriptions.Item>
            <Descriptions.Item label="Зачтено залогом">
              {formatMoney(order.deposit_applied)}
            </Descriptions.Item>
          </Descriptions>
          {isPositiveMoney(order.debt) ? (
            canIssueWithDebt ? (
              <Alert
                type="warning"
                showIcon
                message="Есть задолженность. Обычная выдача заблокирована."
                description={
                  <Space direction="vertical" size="small" style={{ width: "100%" }}>
                    <Typography.Text>
                      Администратор может выдать с долгом — отметьте флаг и укажите обязательный
                      комментарий.
                    </Typography.Text>
                    <Switch
                      checked={issuedWithDebt}
                      onChange={setIssuedWithDebt}
                      checkedChildren="С долгом"
                      unCheckedChildren="Без долга"
                    />
                  </Space>
                }
              />
            ) : (
              <Alert
                type="error"
                showIcon
                message="Выдача невозможна: по заказу есть долг"
                description="Погасите долг или обратитесь к администратору с правом выдачи с долгом."
              />
            )
          ) : (
            !hasPendingLoaner && (
              <Alert
                type="success"
                showIcon
                message="Долга нет. Подтвердите передачу оборудования клиенту."
              />
            )
          )}
        </Space>
      ) : (
        <Typography.Paragraph type="secondary">
          {ORDER_STATUS_LABELS[order.status]} →{" "}
          <strong>{ORDER_STATUS_LABELS[transitionTarget]}</strong>
        </Typography.Paragraph>
      )}
      {reasonRequired && (
        <Typography.Text strong>Укажите причину для истории заказа</Typography.Text>
      )}
      <Input.TextArea
        aria-required={reasonRequired || issuedWithDebt}
        rows={2}
        aria-label="Комментарий к переходу"
        style={{ marginTop: 12 }}
        placeholder={
          transitionTarget === "issued" && issuedWithDebt
            ? "Комментарий обязателен при выдаче с долгом"
            : reasonRequired
              ? "Причина обязательна"
              : "Комментарий (необязательно)"
        }
        value={transitionComment}
        onChange={(e) => setTransitionComment(e.target.value)}
      />
    </Modal>
  );
}
