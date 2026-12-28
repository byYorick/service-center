import { TechnicalLibrary } from "@/pages/knowledge/TechnicalLibrary";
import { rememberRepair } from "@/shared/lastRepair";
import { useEffect } from "react";
import { OrderTimeline } from "./OrderTimeline";
import { OrderHandover } from "./OrderHandover";
import { Review } from "./Review";
import { routeId } from "@/shared/routeId";
import { useState } from "react";
import { OrderRoute } from "./OrderRoute";
import { OrderStage, EstimatePanel } from "./OrderStage";
import { useOrderFlow, isStage, isStatus, stages, type Stage } from "./useOrderFlow";
import { OrderSectionBar } from "./OrderSectionBar";
import type { TabsProps } from "antd";
import { Alert, Space, Spin, Tabs } from "antd";
import { JournalPanel } from "./diagnostics/JournalPanel";
import { EstimateHistory } from "./diagnostics/EstimateHistory";
import { ApprovalPanel } from "./diagnostics/ApprovalPanel";
import { AttachmentPanel } from "./diagnostics/AttachmentPanel";
import { OrderEquipmentPanel } from "@/pages/equipment/OrderEquipmentPanel";
import dayjs from "dayjs";
import { Link, useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useOrder, useOrderHistory } from "@/api/hooks/useOrders";
import type { OrderStatus, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";

import { PERM_CHANGE_REPAIR_ORDER, PERM_VIEW_COST } from "@/shared/permissions";
import { QualityPanel } from "./quality/QualityPanel";
import { OrderLoanersPanel } from "./OrderLoanersPanel";
import { OrderRequirementsPanel } from "./OrderRequirementsPanel";
import { OrderPaymentsPanel } from "./OrderPaymentsPanel";
import { useLocation, useSearchParams } from "react-router-dom";
import "./Repair.css";
import { OrderSummary } from "./OrderSummary";
import { OrderHeader } from "./OrderHeader";
import { OrderMetaPanel } from "./OrderMetaPanel";
import { OrderWorksPanel } from "./OrderWorksPanel";
import { OrderPartsPanel } from "./OrderPartsPanel";
export function OrderDetailPage() {
  const { id } = useParams();
  const validId = routeId(id);

  const orderQuery = useOrder(validId);
  const order = orderQuery.data;
  if (!validId) {
    return <Alert type="error" showIcon message="Некорректный идентификатор заказа" />;
  }

  if (orderQuery.isLoading) {
    return <Spin />;
  }

  if (orderQuery.isError || !order) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(orderQuery.error, "Не удалось загрузить заказ")}
      />
    );
  }

  return <OrderDetail key={order.id} order={order} />;
}
function OrderDetail({ order }: { order: RepairOrder }) {
  const [target, setTarget] = useState<OrderStatus | null>(null);
  const [warranty, setWarranty] = useState(false);

  const historyQuery = useOrderHistory(order.id);
  const flow = useOrderFlow(order, historyQuery.data ?? []);
  const { hasPermission, role, me } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canAssignTechnician = role === "admin" || role === "receptionist";
  const workshop = role === "admin" || role === "technician";

  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const stage = params.get("stage");
  const selected = isStage(stage) ? stage : undefined;
  const tab = selected ? stages[selected][1] : (params.get("tab") ?? stages[order.status][1]);
  function openStage(key: Stage | "loaners") {
    const next = new URLSearchParams(params);
    if (key === order.status) return followStatus();
    if (key === "loaners") next.delete("stage");
    else next.set("stage", key);
    next.set("tab", key === "loaners" ? key : stages[key][1]);
    setParams(next, { state: location.state });
  }
  function chooseRoute(key: Stage | "loaners") {
    if (key === "loaners" || !isStatus(key)) return openStage(key);
    if (key === order.status) return followStatus();
    if (flow.allowed.includes(key)) setTarget(key);
  }
  function followStatus() {
    const next = new URLSearchParams(params);
    next.delete("tab");
    next.delete("stage");
    setParams(next, { replace: true, state: location.state });
    window.scrollTo({ top: 0 });
  }
  function changeTab(value: string) {
    const next = new URLSearchParams(params);
    next.delete("stage");
    next.set("tab", value);
    setParams(next, { replace: true, state: location.state });
    const panel = document.querySelector(".order-layout");
    if (panel && panel.getBoundingClientRect().top < 80) panel.scrollIntoView();
  }

  const readonly = Boolean(order?.is_readonly);
  const sections: NonNullable<TabsProps["items"]> = [
    {
      key: "overview",
      label: "Обзор",
      children: (
        <Space direction="vertical" style={{ width: "100%" }}>
          <OrderMetaPanel order={order} />
          <OrderEquipmentPanel
            order={order}
            editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
          />
        </Space>
      ),
    },
    {
      key: "diagnostics",
      label: "Диагностика",
      children: (
        <JournalPanel
          order={order.id}
          canWrite={
            !readonly &&
            hasPermission(PERM_CHANGE_REPAIR_ORDER) &&
            (role === "admin" || role === "technician")
          }
          canAddendum={readonly && role === "admin"}
        />
      ),
    },
    {
      key: "approvals",
      label: "Согласование",
      children: (
        <ApprovalPanel
          order={order.id}
          client={order.client}
          estimate={order.estimate}
          editable={!readonly && canAssignTechnician}
        />
      ),
    },
    {
      key: "work",
      label: "Работы и детали",
      children: (
        <Space direction="vertical" style={{ width: "100%" }}>
          <OrderWorksPanel order={order} />
          <OrderPartsPanel order={order} />
          <OrderRequirementsPanel order={order} />
          {workshop && (
            <AttachmentPanel
              order={order.id}
              editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
              captureKind="repair"
            />
          )}
        </Space>
      ),
    },
    {
      key: "attachments",
      label: "Фото и документы",
      children: (
        <AttachmentPanel
          order={order.id}
          editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
          captureKind={order.status === "in_repair" ? "repair" : "intake"}
        />
      ),
    },
    {
      key: "quality",
      label: "Испытания",
      children: (
        <QualityPanel
          order={order}
          canTest={
            !readonly &&
            hasPermission(PERM_CHANGE_REPAIR_ORDER) &&
            (role === "admin" || role === "technician")
          }
          admin={role === "admin"}
        />
      ),
    },
    {
      key: "estimate",
      label: "Смета",
      children: (
        <>
          {" "}
          <EstimatePanel
            order={order}
            editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
          />
          <EstimateHistory order={order.id} />{" "}
        </>
      ),
    },
    { key: "stock", label: "Склад и резервы", children: <OrderRequirementsPanel order={order} /> },
    {
      key: "payment",
      label: "Расчёты",
      children: tab === "payment" ? <OrderPaymentsPanel order={order} /> : null,
    },
    { key: "loaners", label: "Подмена", children: <OrderLoanersPanel order={order} /> },
    {
      key: "handover",
      label: "Выдача",
      children: <OrderHandover order={order} flow={flow} navigate={changeTab} />,
    },
    {
      key: "history",
      label: "Хронология",
      children: tab === "history" ? <OrderTimeline order={order} navigate={changeTab} /> : null,
    },
  ];
  sections.push({
    key: "library",
    label: "Документация",
    children: (
      <TechnicalLibrary key={order.equipment_model} initialModel={order.equipment_model} inOrder />
    ),
  });
  const activeTab = sections.some((section) => section.key === tab) ? tab : "overview";
  const activeSection = sections.find((section) => section.key === activeTab);
  useEffect(() => {
    if (me && !order.closed_at)
      rememberRepair({
        user: me.id,
        id: order.id,
        technician: order.technician,
        tab: activeTab,
        stage: selected,
      });
  }, [me, order, activeTab, selected]);
  return (
    <div className="repair-page">
      <OrderHeader
        order={order}
        showHistory={() => changeTab("history")}
        showLoaners={() => openStage("loaners")}
        transitionTarget={target}
        setTransitionTarget={setTarget}
        warrantyOpen={warranty}
        setWarrantyOpen={setWarranty}
        canOpenWarranty={!!flow.canWarranty}
        onTransition={followStatus}
      />
      <div className="repair-box order-progress">
        <div className="order-facts">
          <div>
            <span>Оборудование</span>
            <strong>{order.device_label}</strong>
          </div>
          <div>
            <span>Клиент</span>
            <Link to={`/clients/${order.client}`}>{order.client_name || "#" + order.client}</Link>
            {order.client_phone && (
              <a className="order-phone" href={"tel:" + order.client_phone.replace(/[^+0-9]/g, "")}>
                {order.client_phone}
              </a>
            )}
          </div>
          <div>
            <span>Мастер</span>
            {order.technician_name || "Не назначен"}
          </div>
          <div>
            <span>{order.closed_at ? "Выдан" : "Срок"}</span>
            <strong className={order.is_overdue ? "overdue" : undefined}>
              {order.closed_at || order.promised_at
                ? dayjs(order.closed_at ?? order.promised_at).format("DD.MM.YYYY HH:mm")
                : "Не указан"}
            </strong>
          </div>
        </div>
        {order.defect_declared && (
          <div className="order-defect">
            <span>Неисправность</span> {order.defect_declared}
          </div>
        )}
        <OrderRoute
          order={order}
          flow={flow}
          selected={selected}
          open={openStage}
          choose={chooseRoute}
        />
      </div>
      {historyQuery.isError && (
        <Alert type="warning" message="Не удалось загрузить историю статусов" />
      )}
      <div
        className="order-layout"
        data-billing={
          ["ready", "declined", "irreparable"].includes(order.status) &&
          !selected &&
          activeTab === stages[order.status][1]
        }
      >
        <div>
          <OrderStage
            stage={selected ?? order.status}
            order={order}
            flow={flow}
            open={openStage}
            transition={setTarget}
            tab={activeTab}
            tabLabel={typeof activeSection?.label === "string" ? activeSection.label : undefined}
          />
          <Tabs
            activeKey={activeTab}
            id="order-sections"
            items={sections}
            onChange={changeTab}
            renderTabBar={() => (
              <OrderSectionBar
                stage={selected ?? order.status}
                items={sections}
                value={activeTab}
                onChange={changeTab}
              />
            )}
          />
        </div>
        <aside className="order-summary">
          <div className="order-tools">
            <Review id={order.id} closed={!!order.closed_at} navigate={changeTab} />
          </div>
          <OrderSummary
            onPayments={() => changeTab("payment")}
            order={order}
            canViewCost={canViewCost}
          />
          {activeTab !== "payment" && (
            <OrderPaymentsPanel order={order} compact onJournal={() => changeTab("payment")} />
          )}
        </aside>
      </div>
    </div>
  );
}
