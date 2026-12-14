import { Alert, Button, Card, Flex, Form, Input, Typography, Space } from "antd";
import { Link } from "react-router-dom";
import { useUpdateOrder } from "@/api/hooks/useOrders";
import { getApiErrorDetail } from "@/api/errors";
import type { RepairOrder, OrderStatus } from "@/api/types";
import { notification } from "@/shared/feedback";
import { formatMoney } from "@/shared/money";
import { isStatus, stages, stamp, type OrderFlow, type Stage } from "./useOrderFlow";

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
  order: RepairOrder;
  flow: OrderFlow;
  open: (key: Stage) => void;
  transition: (target: OrderStatus) => void;
  warranty: () => void;
};
export function OrderStage({ stage, order, flow, open, transition, warranty }: Props) {
  const info = flow.info(stage);
  const { routes, blocked } = order.navigation;
  const targets = info.current
    ? routes[order.status].filter(isStatus)
    : info.available && isStatus(stage)
      ? [stage]
      : [];
  const back = order.status === "quality_check" && stage === "in_repair";
  const actions: Partial<Record<Stage, Stage[]>> = {
    diagnostics: ["estimate"],
    estimate: ["approval"],
    approval: ["stock"],
    stock: ["awaiting_parts", "in_repair"],
    ready: ["payment"],
    payment: ["issued"],
    issued: ["warranty"],
  };
  const links = new Set<Stage>(actions[stage]);
  for (const key of routes[stage] ?? []) {
    if (isStatus(key) && !targets.includes(key) && key !== order.status) links.add(key);
  }
  const hint =
    stage === "issued" && info.current
      ? "Заказ закрыт. Документы доступны в меню печати."
      : stage === "warranty" && flow.expired
        ? "Срок гарантии истёк."
        : stages[stage][2];
  return (
    <Card size="small" styles={{ body: { overflowWrap: "anywhere" } }}>
      <Space direction="vertical" style={{ width: "100%" }}>
        <Flex wrap align="center" justify="space-between" gap={8}>
          <Typography.Title level={4} style={{ margin: 0 }}>
            {stages[stage][0]}
          </Typography.Title>
          <Button
            size="small"
            onClick={() => document.getElementById("order-route")?.scrollIntoView()}
          >
            К схеме
          </Button>
        </Flex>
        <Typography.Text>
          {info.description} · {info.responsible}
        </Typography.Text>
        {info.current && stage !== "issued" && order.promised_at && (
          <Typography.Text type={order.is_overdue ? "danger" : "secondary"}>
            Срок заказа · {stamp(order.promised_at)}
          </Typography.Text>
        )}
        {info.start && !info.visits.length && (
          <Typography.Text type="secondary">
            {stamp(info.start)}
            {info.end && " — " + stamp(info.end)}
          </Typography.Text>
        )}
        {info.visits.map(({ event, next, duration, end }, index) => (
          <div key={event.id}>
            <Typography.Text type="secondary">
              {info.visits.length > 1 ? "Цикл " + (index + 1) + " · " : ""}
              {stamp(event.created_at)}
              {end && stage !== "issued" ? " — " + stamp(end) : ""}{" "}
              {stage !== "issued" ? " · " + duration : ""} · {event.user_name || "#" + event.user}
            </Typography.Text>
            {event.comment && <div>{event.comment}</div>}
            {next && (
              <div>
                Итог → {stages[next.to_status][0]}
                {next.comment ? " · " + next.comment : ""}
              </div>
            )}
          </div>
        ))}
        {stage === "warranty" && <div>Гарантийных возвратов · {order.warranty_children_count}</div>}
        {(!order.is_readonly || stage === "warranty" || info.current) && (
          <Typography.Text>{hint}</Typography.Text>
        )}
        {info.blocked && <Alert type="warning" showIcon message={info.blocked} />}
        {!info.current && !info.available && !info.blocked && isStatus(stage) && (
          <Typography.Text type="secondary">
            Прямого перехода из текущего статуса нет.
          </Typography.Text>
        )}
        {info.current &&
          Object.entries(blocked).map(
            ([target, reason]) =>
              isStatus(target) && (
                <Alert
                  key={target}
                  type="warning"
                  showIcon
                  message={stages[target][0] + " · " + reason}
                />
              ),
          )}
        <Flex wrap gap={8}>
          {targets
            .filter((key) => flow.allowed.includes(key))
            .map((key) => (
              <Button key={key} type="primary" onClick={() => transition(key)}>
                {key === "issued" && order.navigation.can_issue_with_debt
                  ? "Выдать с долгом"
                  : "Перевести → " + stages[key][0]}
              </Button>
            ))}
          {back && (
            <Button type="primary" onClick={() => open("quality_check")}>
              Оформить возврат через испытания
            </Button>
          )}
          {stage === "warranty" && flow.canWarranty && (
            <Button type="primary" onClick={warranty}>
              Открыть гарантийный возврат
            </Button>
          )}
          {flow.supply && ["stock", "awaiting_parts"].includes(stage) && (
            <Link to={`/procurement?tab=requests&order=${order.id}`}>
              Заявки и поставки по заказу
            </Link>
          )}
          {Array.from(links).map((key) => (
            <Button key={key} onClick={() => open(key)}>
              Открыть · {stages[key][0]}
            </Button>
          ))}
          {!info.current && (
            <Button onClick={() => open(order.status)}>Вернуться к текущему этапу</Button>
          )}
        </Flex>
      </Space>
    </Card>
  );
}
