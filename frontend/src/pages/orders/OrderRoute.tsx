import { useState } from "react";
import { Button, Flex, Tag, theme, Tooltip, Typography } from "antd";
import {
  BranchesOutlined,
  UndoOutlined,
  CheckCircleFilled,
  LockOutlined,
  NodeIndexOutlined,
  RightOutlined,
} from "@ant-design/icons";
import type { CSSProperties } from "react";
import type { RepairOrder } from "@/api/types";
import { isStage, stageKeys, stages, stamp, type OrderFlow, type Stage } from "./useOrderFlow";
import "./OrderRoute.css";

type Props = {
  order: RepairOrder;
  flow: OrderFlow;
  selected?: Stage;
  open: (key: Stage | "loaners") => void;
};

export function OrderRoute({ order, flow, selected, open }: Props) {
  const [expanded, setExpanded] = useState(true);
  const { token: t } = theme.useToken();
  const colors = {
    "--line": t.colorBorder,
    "--muted": t.colorTextSecondary,
    "--ink": t.colorText,
    "--card": t.colorBgContainer,
    "--soft": t.colorFillQuaternary,
    "--blue": t.colorPrimaryText,
    "--tint": t.colorPrimaryBg,
    "--green": t.colorSuccessTextActive,
    "--amber": t.colorWarningTextActive,
    "--warning": t.colorWarningBg,
  } as CSSProperties;
  function node(key: Stage, index: number) {
    const data = flow.info(key);
    const title = stages[key][0];
    const exits = order.navigation.routes[key];
    const details = (
      <>
        <div>{data.responsible}</div>
        {data.start && (
          <div>
            {stamp(data.start)} {data.end && " → " + stamp(data.end)}{" "}
            {data.visit && " · " + data.visit.duration}
          </div>
        )}
        {data.visit?.event.comment && (
          <div style={{ maxHeight: 90, overflow: "hidden" }}>{data.visit.event.comment}</div>
        )}
        {data.blocked && <div>{data.blocked}</div>}
        <div>{stages[key][2]}</div>
      </>
    );
    const branch = key === "declined" || key === "irreparable";
    return (
      <div key={key} className={"route-cell route-" + key}>
        <Tooltip title={details} trigger={["hover", "focus"]} mouseEnterDelay={0.45}>
          <button
            type="button"
            className="route-node"
            data-state={data.state}
            aria-label={"Этап " + title}
            aria-current={data.current ? "step" : undefined}
            aria-pressed={selected === key}
            onClick={() => open(key)}
          >
            <span className="route-number">
              {data.state === "past" ? (
                <CheckCircleFilled />
              ) : data.state === "blocked" ? (
                <LockOutlined />
              ) : branch ? (
                <BranchesOutlined />
              ) : (
                String(index + 1).padStart(2, "0")
              )}
            </span>
            <span className="route-body">
              <strong>{title}</strong>
              <span className="route-result">
                {data.description}
                {data.visit && key !== "issued" ? " · " + data.visit.duration : ""}
              </span>
              {branch ? (
                <span>
                  Из этапов{" "}
                  {Object.keys(order.navigation.routes)
                    .filter(isStage)
                    .filter((source) => order.navigation.routes[source].includes(key))
                    .map((source) => stages[source][0])
                    .join(", ")}{" "}
                  → Выдача
                </span>
              ) : (
                <span>{data.responsible}</span>
              )}
              {data.start && key !== "issued" && (
                <span>
                  {stamp(data.start)}
                  {data.end ? " — " + stamp(data.end) : ""}
                </span>
              )}
              {key === "quality_check" && exits?.includes("in_repair") && (
                <span className="route-mobile">
                  <UndoOutlined /> При неудаче в ремонт
                </span>
              )}
              {key === "stock" && <span className="route-mobile">В наличии → Ремонт</span>}
            </span>
          </button>
        </Tooltip>
      </div>
    );
  }
  return (
    <section id="order-route" aria-label="Маршрут заказа" className="order-route" style={colors}>
      <Flex align="center" justify="space-between" wrap gap={8}>
        <Flex align="center" gap={8}>
          <NodeIndexOutlined style={{ color: t.colorPrimary, fontSize: 19 }} />
          <Typography.Text strong>Маршрут заказа</Typography.Text>
        </Flex>
        <Flex wrap gap={6}>
          <Button size="small" type="primary" onClick={() => open(order.status)}>
            Открыть текущий этап
          </Button>
          <Button size="small" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
            {expanded ? "Свернуть схему" : "Показать схему"}
          </Button>
        </Flex>
      </Flex>
      <div className="route-hint">
        {stages[order.status][0]} ·{" "}
        {order.status === "issued" ? "Заказ закрыт" : stages[order.status][2]}
      </div>
      {expanded && (
        <>
          <div className="route-map">
            {stageKeys.map(node)}
            <div className="route-stock-arc">← В наличии сразу в ремонт</div>
            <div className="route-return-arc">
              <UndoOutlined /> Возврат с причиной
            </div>
          </div>
          <Flex gap={4} wrap align="center" style={{ marginBlock: 12 }}>
            <Tag color="blue">Текущий</Tag>
            <Tag color="green">Пройден</Tag>
            <Tag>Пунктир · доступен переход</Tag>
            <Tag color="gold">Заблокирован</Tag>
            <Typography.Text type="secondary">
              Выберите этап, чтобы открыть его данные и действия.
            </Typography.Text>
          </Flex>
        </>
      )}
      <Typography.Text strong>Параллельные процессы</Typography.Text>
      <div className="route-parallel">
        {flow.processes.map((p) => (
          <button type="button" key={p.label} onClick={() => open(p.stage)}>
            <span>
              <strong>{p.label}</strong>
              <span>{p.value}</span>
            </span>
            <RightOutlined />
          </button>
        ))}
      </div>
    </section>
  );
}
