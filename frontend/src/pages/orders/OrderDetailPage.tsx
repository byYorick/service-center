import { useState, useRef, useEffect } from "react";
import { OrderRoute } from "./OrderRoute";
import { OrderStage, EstimatePanel } from "./OrderStage";
import { useOrderFlow, isStage, stages, type Stage } from "./useOrderFlow";
import { OrderSectionBar } from "./OrderSectionBar";
import type { TabsProps } from "antd";
import { Alert, Card, Descriptions, Space, Spin, Table, Tabs, Typography } from "antd";
import { JournalPanel } from "./diagnostics/JournalPanel";
import { ApprovalPanel } from "./diagnostics/ApprovalPanel";
import { AttachmentPanel } from "./diagnostics/AttachmentPanel";
import { OrderEquipmentPanel } from "@/pages/equipment/OrderEquipmentPanel";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useOrder, useOrderHistory } from "@/api/hooks/useOrders";
import type { OrderStatus, OrderStatusChange, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { ORDER_STATUS_LABELS } from "@/shared/labels";
import { formatMoney, isPositiveMoney } from "@/shared/money";
import { PERM_CHANGE_REPAIR_ORDER, PERM_VIEW_COST } from "@/shared/permissions";
import { QualityPanel } from "./quality/QualityPanel";
import { OrderLoanersPanel } from "./OrderLoanersPanel";
import { OrderRequirementsPanel } from "./OrderRequirementsPanel";
import { OrderPaymentsPanel } from "./OrderPaymentsPanel";
import { useLocation, useSearchParams } from "react-router-dom";
import { Grid } from "antd";
import { DocumentLayout } from "@/components/DocumentLayout";
import { OrderHeader } from "./OrderHeader";
import { OrderMetaPanel } from "./OrderMetaPanel";
import { OrderWorksPanel } from "./OrderWorksPanel";
import { OrderPartsPanel } from "./OrderPartsPanel";
function TotalsPanel({ order, canViewCost }: { order: RepairOrder; canViewCost: boolean }) {
  // Итоги только с сервера (BR-18 / AR-24) — не пересчитываем в браузере.
  return (
    <Card title="Итоги" size="small">
      <Descriptions column={1} size="small">
        <Descriptions.Item label="Работы">{formatMoney(order.works_total)}</Descriptions.Item>
        <Descriptions.Item label="Запчасти">{formatMoney(order.parts_total)}</Descriptions.Item>
        <Descriptions.Item label="Подмена">{formatMoney(order.loaner_total)}</Descriptions.Item>
        <Descriptions.Item label="Скидка">{formatMoney(order.discount)}</Descriptions.Item>
        <Descriptions.Item label="Итого">
          <Typography.Text strong>{formatMoney(order.total)}</Typography.Text>
        </Descriptions.Item>
        {canViewCost && order.cost_total != null ? (
          <Descriptions.Item label="Себестоимость">
            {formatMoney(order.cost_total)}
          </Descriptions.Item>
        ) : null}
        {canViewCost && order.margin != null ? (
          <Descriptions.Item label="Маржа">{formatMoney(order.margin)}</Descriptions.Item>
        ) : null}
        <Descriptions.Item label="Оплачено">{formatMoney(order.paid)}</Descriptions.Item>
        <Descriptions.Item label="Зачтено залогом">
          {formatMoney(order.deposit_applied)}
        </Descriptions.Item>
        <Descriptions.Item label="Долг">
          <Typography.Text type={isPositiveMoney(order.debt) ? "danger" : undefined}>
            {formatMoney(order.debt)}
          </Typography.Text>
        </Descriptions.Item>
      </Descriptions>
    </Card>
  );
}

export function OrderDetailPage() {
  const { id } = useParams();
  const orderId = id ? Number.parseInt(id, 10) : undefined;
  const validId = Number.isFinite(orderId) ? orderId : undefined;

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
  const workspace = useRef<HTMLDivElement>(null);
  const historyQuery = useOrderHistory(order.id);
  const flow = useOrderFlow(order, historyQuery.data ?? []);
  const { hasPermission, role } = useAuth();
  const canViewCost = hasPermission(PERM_VIEW_COST);
  const canAssignTechnician = role === "admin" || role === "receptionist";

  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const stage = params.get("stage");
  const selected = isStage(stage) ? stage : undefined;
  const tab = selected ? stages[selected][1] : (params.get("tab") ?? "overview");
  useEffect(() => {
    if (selected) workspace.current?.scrollIntoView();
  }, [selected]);
  function openStage(key: Stage | "loaners", replace = false) {
    const next = new URLSearchParams(params);
    if (key === "loaners") next.delete("stage");
    else next.set("stage", key);
    next.set("tab", key === "loaners" ? key : stages[key][1]);
    setParams(next, { replace, state: location.state });
    if (key === "loaners" || key === selected)
      requestAnimationFrame(() => workspace.current?.scrollIntoView());
  }
  function changeTab(value: string) {
    const next = new URLSearchParams(params);
    next.delete("stage");
    next.set("tab", value);
    setParams(next, { replace: true, state: location.state });
  }
  const wide = Grid.useBreakpoint().lg;

  const readonly = Boolean(order?.is_readonly);
  const historyColumns: ColumnsType<OrderStatusChange> = [
    {
      title: "Когда",
      dataIndex: "created_at",
      key: "created_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Из",
      dataIndex: "from_status",
      key: "from_status",
      render: (v: string) => (v ? (ORDER_STATUS_LABELS[v as OrderStatus] ?? v) : "—"),
    },
    {
      title: "В",
      dataIndex: "to_status",
      key: "to_status",
      render: (v: string) => ORDER_STATUS_LABELS[v as OrderStatus] ?? v,
    },
    {
      title: "Кто",
      dataIndex: "user_name",
      key: "user_name",
      render: (v: string | undefined, row) => v || `#${row.user}`,
    },
    { title: "Комментарий", dataIndex: "comment", key: "comment" },
  ];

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
        <EstimatePanel
          order={order}
          editable={!readonly && hasPermission(PERM_CHANGE_REPAIR_ORDER)}
        />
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
      key: "history",
      label: "История статусов",
      children: (
        <Table<OrderStatusChange>
          size="small"
          scroll={{ x: "max-content" }}
          rowKey="id"
          loading={historyQuery.isFetching}
          columns={historyColumns}
          dataSource={historyQuery.data}
          pagination={false}
          locale={{ emptyText: "История пуста" }}
        />
      ),
    },
  ];
  const activeTab = sections.some((section) => section.key === tab) ? tab : "overview";
  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <OrderHeader
        key={order.id}
        order={order}
        showLoaners={() => openStage("loaners")}
        transitionTarget={target}
        setTransitionTarget={setTarget}
        transitions={flow.allowed}
        warrantyOpen={warranty}
        setWarrantyOpen={setWarranty}
        canOpenWarranty={!!flow.canWarranty}
        onTransition={(key) => openStage(key, true)}
      />
      <Typography.Text strong>
        {[
          order.device_label,
          order.client_name,
          order.technician_name,
          order.promised_at && dayjs(order.promised_at).format("DD.MM.YYYY HH:mm"),
        ]
          .filter(Boolean)
          .join(" · ")}
      </Typography.Text>
      {order.defect_declared && <Typography.Text>{order.defect_declared}</Typography.Text>}
      <OrderRoute order={order} flow={flow} selected={selected} open={openStage} />
      <div ref={workspace} style={{ scrollMarginTop: 12 }}>
        {historyQuery.isError && (
          <Alert type="warning" message="Не удалось загрузить историю статусов" />
        )}
        {selected && (
          <div style={{ marginBottom: 12 }}>
            <OrderStage
              stage={selected}
              order={order}
              flow={flow}
              open={openStage}
              transition={setTarget}
              warranty={() => setWarranty(true)}
            />
          </div>
        )}
        <DocumentLayout
          summary={
            <Space direction="vertical" style={{ width: "100%" }}>
              <TotalsPanel order={order} canViewCost={canViewCost} />
              {activeTab !== "payment" && <OrderPaymentsPanel key={order.id} order={order} />}
            </Space>
          }
        >
          <Tabs
            key={order.id}
            activeKey={activeTab}
            onChange={changeTab}
            tabPosition="top"
            size={wide ? "middle" : "small"}
            id="order-sections"
            items={sections}
            renderTabBar={() => (
              <OrderSectionBar items={sections} value={activeTab} onChange={changeTab} />
            )}
          />
        </DocumentLayout>
      </div>
    </Space>
  );
}
