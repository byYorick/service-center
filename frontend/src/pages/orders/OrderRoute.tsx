import { useState } from "react";
import { Button, Drawer, Tooltip } from "antd";
import { CheckOutlined, RightOutlined, UnorderedListOutlined } from "@ant-design/icons";
import type { RepairOrder } from "@/api/types";
import { isStatus, stageKeys, stages, stamp, type OrderFlow, type Stage } from "./useOrderFlow";
import "./OrderRoute.css";

type Props = {
  order: RepairOrder;
  flow: OrderFlow;
  selected?: Stage;
  open: (key: Stage | "loaners") => void;
  choose: (key: Stage | "loaners") => void;
};

function routeSteps(order: RepairOrder, flow: OrderFlow): Stage[] {
  const branch = (["declined", "irreparable"] as const).find(
    (key) => order.status === key || flow.info(key).visit,
  );
  const steps: Stage[] = ["accepted", "diagnostics", "approval", "in_repair", "quality_check"];
  if (order.status === "awaiting_parts" || flow.info("awaiting_parts").visit)
    steps.splice(3, 0, "awaiting_parts");
  if (branch)
    return [...steps.filter((key) => key === "accepted" || flow.info(key).visit), branch, "issued"];
  return [...steps, order.status === "issued" ? "issued" : "ready"];
}

export function OrderRoute({ order, flow, selected, open, choose }: Props) {
  const [expanded, setExpanded] = useState(false);
  const steps = routeSteps(order, flow);
  const currentStep = steps.indexOf(order.status);
  const pick = (key: Stage | "loaners") => {
    setExpanded(false);
    choose(key);
  };
  const inspect = (key: Stage | "loaners") => {
    setExpanded(false);
    open(key);
  };
  return (
    <section id="order-route" aria-label="Маршрут заказа">
      <div className="repair-track">
        <nav aria-label="Этапы ремонта">
          {steps.map((key, i) => {
            const info = flow.info(key);
            const label =
              key === "ready" ? "Выдача" : key === "awaiting_parts" ? "Запчасти" : stages[key][0];
            // Повторный переход может быть доступен и для уже пройденного этапа.
            const done =
              (i < currentStep && (key === "accepted" || !!info.visit)) ||
              (key === "issued" && info.current);
            const canChoose = info.current || info.available;
            return (
              <div
                key={key}
                className={"route-" + key}
                data-highlight={
                  key === (selected && steps.includes(selected) ? selected : order.status)
                }
              >
                <Tooltip
                  title={
                    info.blocked ||
                    (info.available
                      ? "Переход потребует подтверждения"
                      : key === "issued"
                        ? "Заказ закрыт"
                        : stages[key][2])
                  }
                  mouseEnterDelay={0.65}
                >
                  <button
                    type="button"
                    className="repair-step"
                    data-done={done}
                    aria-label={"Этап " + stages[key][0]}
                    aria-current={info.current ? "step" : undefined}
                    aria-pressed={key === selected}
                    disabled={!canChoose}
                    onClick={() => pick(key)}
                  >
                    <span>{done ? <CheckOutlined /> : i + 1}</span>
                    {label}
                  </button>
                </Tooltip>
              </div>
            );
          })}
        </nav>
        <Button
          type="text"
          icon={<UnorderedListOutlined aria-hidden="true" />}
          onClick={() => setExpanded(true)}
        >
          Все этапы
        </Button>
      </div>
      <Drawer
        title="Маршрут заказа"
        width={450}
        open={expanded}
        onClose={() => setExpanded(false)}
        destroyOnHidden
      >
        <p>Смена статуса требует подтверждения. Разделы заказа открываются вкладками ниже.</p>
        <div className="repair-map">
          {stageKeys.map((key) => {
            const info = flow.info(key);
            const canChoose = !isStatus(key) || info.current || info.available;
            return (
              <button
                type="button"
                key={key}
                aria-current={info.current ? "step" : undefined}
                disabled={!canChoose}
                onClick={() => (canChoose && isStatus(key) ? pick(key) : inspect(key))}
              >
                <div>
                  <strong>{stages[key][0]}</strong>
                  <span>
                    {info.blocked || info.description} · {info.responsible}
                  </span>
                  {info.start && (
                    <span>
                      {stamp(info.start)} {info.end && " — " + stamp(info.end)}{" "}
                      {info.visit && key !== "issued" && " · " + info.visit.duration}
                    </span>
                  )}
                </div>
                <RightOutlined />
              </button>
            );
          })}
          <h3>По заказу</h3>
          {flow.processes.map((p) => (
            <button key={p.label} type="button" onClick={() => inspect(p.stage)}>
              <div>
                <strong>{p.label}</strong>
                <span>{p.value}</span>
              </div>
              <RightOutlined />
            </button>
          ))}
        </div>
      </Drawer>
    </section>
  );
}
