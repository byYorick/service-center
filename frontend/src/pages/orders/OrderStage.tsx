import { Button, Card, Dropdown, Form, Input, Space } from "antd";
import { DownOutlined, ArrowRightOutlined, RollbackOutlined } from "@ant-design/icons";
import { Link } from "react-router-dom";
import { ORDER_TRANSITION_ACTION_LABELS } from "@/shared/labels";
import { useUpdateOrder } from "@/api/hooks/useOrders";
import { getApiErrorDetail } from "@/api/errors";
import type { RepairOrder, OrderStatus } from "@/api/types";
import { notification } from "@/shared/feedback";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { isStatus, stages, type OrderFlow, type Stage } from "./useOrderFlow";

export function EstimatePanel({ order, editable }: { order: RepairOrder; editable: boolean }) {
  const save = useUpdateOrder();
  if (!editable)
    return (
      <Card size="small">
        Смета · {order.estimate == null ? "Нет оценки" : formatMoney(order.estimate)}
      </Card>
    );
  return (
    <Card title="Предварительная смета" size="small">
      <Form
        layout="vertical"
        name="orderEstimate"
        key={order.estimate ?? "empty"}
        initialValues={{ estimate: order.estimate }}
        onFinish={async ({ estimate }) => {
          try {
            await save.mutateAsync({
              id: order.id,
              estimate: estimate?.trim().replace(",", ".") || null,
            });
            notification.success({ message: "Смета сохранена" });
          } catch (e) {
            notification.error({ message: getApiErrorDetail(e, "Не удалось сохранить смету") });
          }
        }}
      >
        <Form.Item
          name="estimate"
          label="Сумма сметы, ₽"
          rules={[
            { pattern: /^\d{1,10}([.,]\d{1,2})?$/, message: "Укажите сумму с точностью до копеек" },
          ]}
        >
          <Input inputMode="decimal" allowClear />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={save.isPending}>
          Сохранить смету
        </Button>
      </Form>
    </Card>
  );
}

type Props = {
  stage: Stage;
  tab: string;
  order: RepairOrder;
  flow: OrderFlow;
  open: (key: Stage | "loaners") => void;
  transition: (target: OrderStatus) => void;
};
const forward: Partial<Record<OrderStatus, OrderStatus>> = {
  accepted: "diagnostics",
  diagnostics: "approval",
  approval: "in_repair",
  awaiting_parts: "in_repair",
  in_repair: "quality_check",
  quality_check: "ready",
  ready: "issued",
  declined: "issued",
  irreparable: "issued",
};
const actions: Partial<Record<OrderStatus, string>> = {
  diagnostics: "Начать диагностику",
  approval: "На согласование",
  in_repair: "Начать ремонт",
  awaiting_parts: "Ожидать запчасти",
  quality_check: "На контроль качества",
  ready: "Готов к выдаче",
  issued: "Выдать",
};

export function OrderStage({ stage, tab, order, flow, open, transition }: Props) {
  const current = order.status;
  const reviewing = stage !== current;
  const browsing = !reviewing && tab !== stages[current][1];
  const info = flow.info(stage);
  const closed = current === "issued";
  const next = forward[current];
  const { blocked, can_issue_with_debt: withDebt } = order.navigation;
  const target =
    reviewing && isStatus(stage) && info.available ? stage : !reviewing ? next : undefined;
  const canAdvance =
    !browsing &&
    target &&
    flow.allowed.includes(target) &&
    !(target === "issued" && (withDebt || flow.pending));
  const reason = browsing ? undefined : reviewing ? info.blocked : next && blocked[next];
  const waitingForLoaner = next === "issued" && !!flow.pending;
  const title = closed && !reviewing ? "Оборудование выдано" : stages[stage][0];
  const due = next === "issued" && !reviewing && isPositiveMoney(order.debt);
  function stageHint() {
    if (browsing && !closed) return "Статус заказа не изменён.";
    if (due)
      return (
        "Осталось принять " + formatMoney(order.debt) + ". Перед выдачей проверьте комплектность."
      );
    if (closed && !reviewing) return "Заказ закрыт. Документы доступны в меню печати.";
    if (reviewing && isStatus(stage)) {
      if (info.available) return "Подтвердите переход, чтобы изменить статус заказа.";
      return info.visit
        ? "Вы просматриваете пройденный этап."
        : "Просмотр этапа. Статус заказа не изменён.";
    }
    if (!reviewing && current === "accepted" && order.technician)
      return "Проверьте комплектность и неисправность.";
    if (stage === "warranty") return info.description;
    if (current === "quality_check" && canAdvance)
      return "Испытания пройдены. Подтвердите готовность оборудования.";
    if (next === "issued" && canAdvance)
      return "Сверьте клиента, аппарат и комплектность. Подтвердите передачу клиенту.";
    return stages[stage][2];
  }
  function actionLabel(key: OrderStatus) {
    if (key === "issued" && withDebt) return "Выдать с долгом";
    if (key === "quality_check" && current === "ready") return "Повторить испытания";
    if (key === "in_repair" && current === "quality_check") return "Вернуть в ремонт";
    return actions[key] ?? ORDER_TRANSITION_ACTION_LABELS[key];
  }
  const options = flow.allowed
    .filter((k) => !(canAdvance && k === target) && !(k === "issued" && waitingForLoaner))
    .map((key) => ({
      key,
      label: actionLabel(key),
      onClick: () => transition(key),
    }));
  const comment = !browsing && stage !== "accepted" && info.visit?.event.comment;
  const showSupply = flow.supply && (stage === "stock" || stage === "awaiting_parts");
  return (
    <>
      <div className="repair-next" data-closed={closed && !reviewing}>
        {closed && !reviewing && <h4>{title}</h4>}
        <p>{stageHint()}</p>
        {comment && <p>{comment}</p>}
        {reason && <p className="repair-warning">{reason}</p>}
        {showSupply && (
          <Link to={`/procurement?tab=requests&order=${order.id}`}>
            Заявки и поставки по заказу
          </Link>
        )}
      </div>
      {(!closed || reviewing) && (
        <section className="repair-actions" aria-label="Действия по этапу">
          <h4>{title}</h4>
          <Space wrap>
            {(reviewing || browsing) && (
              <Button
                aria-label="К текущему этапу"
                title="К текущему этапу"
                className={canAdvance ? "compact-return" : undefined}
                onClick={() => open(current)}
                icon={<RollbackOutlined aria-hidden="true" />}
              >
                К текущему этапу
              </Button>
            )}
            {!reviewing && !browsing && (current === "diagnostics" || current === "approval") && (
              <Button onClick={() => open("estimate")}>Смета</Button>
            )}
            {!reviewing && !browsing && due && !waitingForLoaner && (
              <Button type="primary" onClick={() => open("payment")}>
                К расчётам
              </Button>
            )}
            {!reviewing && !browsing && waitingForLoaner && (
              <Button onClick={() => open("loaners")}>Закрыть подмену</Button>
            )}
            {!reviewing && reason && !!flow.outstanding && current === "in_repair" ? (
              <Button onClick={() => open("stock")}>Проверить запчасти</Button>
            ) : null}
            {!reviewing && !browsing && options.length > 0 && (
              <Dropdown trigger={["click"]} menu={{ items: options }}>
                <Button aria-label="Другие действия" className="other-transitions">
                  <span>Другие действия</span>
                  <DownOutlined aria-hidden="true" />
                </Button>
              </Dropdown>
            )}
            {canAdvance && (
              <Button type="primary" onClick={() => transition(target)}>
                {actionLabel(target)}
                <ArrowRightOutlined aria-hidden="true" />
              </Button>
            )}
          </Space>
        </section>
      )}
    </>
  );
}
