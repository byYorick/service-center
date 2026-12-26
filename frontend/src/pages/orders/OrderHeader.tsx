import dayjs from "dayjs";
import { HistoryOutlined, PrinterOutlined } from "@ant-design/icons";
import { Button, Form, Input, Modal, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";

import { Link, useNavigate } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useOpenWarrantyReturn } from "@/api/hooks/useOrders";
import type { OrderStatus, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PrintLabelButton } from "@/components/PrintLabelButton";
import { ORDER_STATUS_LABELS } from "@/shared/labels";
import { canIssueOrders } from "@/shared/permissions";
import { OrderBackLink } from "./OrderLink";
import { Popover } from "antd";
import { OrderTransitionDialog } from "./OrderTransitionDialog";
type WarrantyFormValues = {
  defect_declared: string;
  comment?: string;
};

export function OrderHeader({
  order,
  showHistory,
  showLoaners,
  transitionTarget,
  setTransitionTarget,
  warrantyOpen,
  setWarrantyOpen,
  canOpenWarranty,
  onTransition,
}: {
  order: RepairOrder;
  showHistory: () => void;
  showLoaners: () => void;
  transitionTarget: OrderStatus | null;
  setTransitionTarget: (key: OrderStatus | null) => void;
  warrantyOpen: boolean;
  setWarrantyOpen: (value: boolean) => void;
  canOpenWarranty: boolean;
  onTransition: (key: OrderStatus) => void;
}) {
  const readonly = Boolean(order.is_readonly);
  const navigate = useNavigate();
  const { role, permissions } = useAuth();

  const showIssueQueue = canIssueOrders(role, permissions);
  const openWarranty = useOpenWarrantyReturn();
  const [warrantyForm] = Form.useForm<WarrantyFormValues>();
  return (
    <>
      <div className="repair-between">
        <Space direction="vertical" size={4}>
          <OrderBackLink />
          <Space align="center" wrap>
            <Typography.Title level={3} style={{ margin: 0 }}>
              Заказ {order.number}
            </Typography.Title>
            <Tag color={order.is_overdue ? "error" : "blue"}>
              {ORDER_STATUS_LABELS[order.status] ?? order.status}
            </Tag>
            {order.is_overdue ? <Tag color="error">Просрочен</Tag> : null}
            {order.urgency === "urgent" ? <Tag color="magenta">Срочный</Tag> : null}
            {order.issued_with_debt ? <Tag color="warning">Выдан с долгом</Tag> : null}
            {order.warranty_of ? (
              <Tag>
                Гарантия по{" "}
                <Link to={`/orders/${order.warranty_of}`}>
                  {order.warranty_of_number ?? `#${order.warranty_of}`}
                </Link>
              </Tag>
            ) : null}
            {readonly ? <Tag>Только чтение</Tag> : null}
          </Space>
        </Space>
        <Space wrap>
          {showIssueQueue && order.status === "ready" ? (
            <Link to={`/orders/issue?client=${order.client}`}>Все заказы клиента к выдаче</Link>
          ) : null}
          <Button
            aria-label="Хронология заказа"
            title="Хронология заказа"
            icon={<HistoryOutlined aria-hidden="true" />}
            onClick={showHistory}
          />
          <Popover
            trigger="click"
            placement="bottom"
            content={
              <Space direction="vertical">
                <Typography.Text type="secondary">Штрихкод {order.barcode}</Typography.Text>
                <PrintLabelButton template="order" objectId={order.id} />
                <PrintDocumentButton documentType="acceptance_act" objectId={order.id} />
                <PrintDocumentButton
                  documentType="acceptance_receipt"
                  objectId={order.id}
                  label="Квитанция"
                />
                {order.closure_type === "repair" ||
                order.status === "ready" ||
                order.status === "issued" ? (
                  <PrintDocumentButton
                    documentType="work_act"
                    objectId={order.id}
                    label="Акт работ"
                  />
                ) : null}
              </Space>
            }
          >
            <Button
              aria-label="Печать"
              title="Печать"
              className="order-print"
              icon={<PrinterOutlined aria-hidden="true" />}
            >
              Печать
            </Button>
          </Popover>
          {canOpenWarranty && order.status === "issued" ? (
            <Button
              onClick={() => {
                setWarrantyOpen(true);
              }}
            >
              Гарантийный возврат
            </Button>
          ) : null}
        </Space>
      </div>
      <Modal
        title="Гарантийный возврат"
        open={warrantyOpen}
        destroyOnHidden
        onCancel={() => {
          if (!openWarranty.isPending) setWarrantyOpen(false);
        }}
        confirmLoading={openWarranty.isPending}
        okText="Открыть гарантию"
        cancelText="Отмена"
        onOk={async () => {
          try {
            const values = await warrantyForm.validateFields();
            const created = await openWarranty.mutateAsync({
              id: order.id,
              defect_declared: values.defect_declared,
              comment: values.comment ?? "",
            });
            setWarrantyOpen(false);
            notification.success({
              message: `Создан заказ ${created.number}`,
            });
            navigate(`/orders/${created.id}`);
          } catch (error) {
            if (error && typeof error === "object" && "errorFields" in error) {
              return;
            }
            notification.error({
              message: getApiErrorDetail(error, "Не удалось открыть гарантийный возврат"),
            });
          }
        }}
      >
        <Typography.Paragraph type="secondary">
          Будет создан новый заказ-наряд. Исходный заказ {order.number} останется выданным.
        </Typography.Paragraph>
        <Typography.Paragraph>
          {order.device_label} · {order.client_name}
          {order.closed_at && (
            <>
              {" "}
              · Гарантия до{" "}
              {dayjs(order.closed_at)
                .add(order.warranty_days * 24, "hour")
                .format("DD.MM.YYYY HH:mm")}
            </>
          )}
        </Typography.Paragraph>
        {order.warranty_children_count > 0 && (
          <Typography.Paragraph type="warning">
            Уже открывали гарантийные заказы ({order.warranty_children_count}). Проверьте, что это
            новое обращение.
          </Typography.Paragraph>
        )}
        <Form name="orderWarranty" form={warrantyForm} layout="vertical" preserve={false}>
          <Form.Item name="defect_declared" label="Неисправность по гарантии">
            <Input.TextArea rows={3} placeholder="Необязательно" />
          </Form.Item>
          <Form.Item name="comment" label="Комментарий">
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
      {transitionTarget && (
        <OrderTransitionDialog
          key={[order.id, order.client, order.total, order.debt, order.status].join(":")}
          order={order}
          transitionTarget={transitionTarget}
          setTransitionTarget={setTransitionTarget}
          showLoaners={showLoaners}
          onTransition={onTransition}
        />
      )}
    </>
  );
}
