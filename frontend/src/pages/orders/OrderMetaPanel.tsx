import { Button, Card, Col, Descriptions, Form, Input, Row, Select } from "antd";
import { notification } from "@/shared/feedback";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useAssignTechnician, useTechnicians, useUpdateOrder } from "@/api/hooks/useOrders";
import type { OrderUrgency, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { formatMoney } from "@/shared/money";
import { applyApiFieldErrors } from "@/shared/form";
import { ORDER_URGENCY_LABELS, ORDER_URGENCY_OPTIONS } from "@/shared/labels";

type MetaFormValues = {
  diagnosis: string;
  completeness: string;
  appearance: string;
  urgency: OrderUrgency;
  promised_at?: string | null;
  discount: string;
  estimate?: string | null;
};

export function OrderMetaPanel({ order }: { order: RepairOrder }) {
  const { role, hasPermission } = useAuth();
  const readonly = Boolean(order.is_readonly) || !hasPermission("orders.change_repairorder");

  const canAssignTechnician = role === "admin" || role === "receptionist";

  const updateOrder = useUpdateOrder();
  const assignTechnician = useAssignTechnician();
  const techniciansQuery = useTechnicians({ enabled: canAssignTechnician });
  const technicians = techniciansQuery.data ?? [];
  const [metaForm] = Form.useForm<MetaFormValues>();
  const [editing, setEditing] = useState(false);
  return (
    <Card
      title="Реквизиты"
      extra={
        !readonly && (
          <Button onClick={() => setEditing(!editing)}>{editing ? "Свернуть" : "Изменить"}</Button>
        )
      }
      size="small"
    >
      <Descriptions column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }} size="small">
        <Descriptions.Item label="Клиент">
          {order.client_name ? (
            <Link to={`/clients/${order.client}`}>{order.client_name}</Link>
          ) : (
            `#${order.client}`
          )}
          {order.client_phone ? ` · ${order.client_phone}` : ""}
        </Descriptions.Item>

        <Descriptions.Item label="Принят">
          {dayjs(order.accepted_at).format("DD.MM.YYYY HH:mm")}
        </Descriptions.Item>
        <Descriptions.Item label="Срок">
          {order.promised_at ? dayjs(order.promised_at).format("DD.MM.YYYY HH:mm") : "—"}
        </Descriptions.Item>
        <Descriptions.Item label="Мастер">
          {canAssignTechnician && !readonly ? (
            <Select
              placeholder="Назначить"
              style={{ width: "100%" }}
              value={order.technician ?? undefined}
              options={technicians.map((u) => ({
                value: u.id,
                label: u.full_name || u.username,
              }))}
              loading={assignTechnician.isPending || techniciansQuery.isLoading}
              onChange={async (value) => {
                if (value == null) {
                  return;
                }
                try {
                  await assignTechnician.mutateAsync({
                    id: order.id,
                    technician: value,
                  });
                  notification.success({ message: "Мастер назначен" });
                } catch (error) {
                  notification.error({
                    message: getApiErrorDetail(error, "Не удалось назначить"),
                  });
                }
              }}
            />
          ) : (
            order.technician_name || "—"
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Срочность">
          {ORDER_URGENCY_LABELS[order.urgency] ?? order.urgency}
        </Descriptions.Item>

        <Descriptions.Item label="Комплектность">{order.completeness || "—"}</Descriptions.Item>
        <Descriptions.Item label="Внешний вид">{order.appearance || "—"}</Descriptions.Item>
        <Descriptions.Item label="Оценка">
          {order.estimate == null ? "—" : formatMoney(order.estimate)}
        </Descriptions.Item>
        <Descriptions.Item label="Диагноз" span={2}>
          {order.diagnosis || "—"}
        </Descriptions.Item>
      </Descriptions>

      {!readonly && editing ? (
        <Form<MetaFormValues>
          form={metaForm}
          name="orderMeta"
          clearOnDestroy
          layout="vertical"
          style={{ marginTop: 16 }}
          key={order.id}
          initialValues={{
            diagnosis: order.diagnosis,
            completeness: order.completeness,
            appearance: order.appearance,
            urgency: order.urgency,
            promised_at: order.promised_at
              ? dayjs(order.promised_at).format("YYYY-MM-DDTHH:mm")
              : undefined,
            discount: order.discount,
            estimate: order.estimate ?? undefined,
          }}
          onFinish={async (values) => {
            try {
              // Соседние разделы могут обновить заказ, пока открыта эта форма.
              const changes = metaForm.getFieldsValue({ filter: (field) => field.touched });
              if ("promised_at" in changes)
                changes.promised_at = values.promised_at
                  ? dayjs(values.promised_at).toISOString()
                  : null;
              if ("discount" in changes)
                changes.discount = values.discount.trim().replace(",", ".");
              if ("estimate" in changes)
                changes.estimate = values.estimate?.trim().replace(",", ".") || null;
              if (Object.keys(changes).length)
                await updateOrder.mutateAsync({ id: order.id, ...changes });
              setEditing(false);
              notification.success({ message: "Заказ сохранён" });
            } catch (error) {
              applyApiFieldErrors(metaForm, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <Row gutter={16}>
            <Col xs={24} md={12}>
              <Form.Item name="diagnosis" label="Диагноз">
                <Input.TextArea rows={2} />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="urgency" label="Срочность">
                <Select options={ORDER_URGENCY_OPTIONS} />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="completeness" label="Комплектность">
                <Input />
              </Form.Item>
            </Col>
            <Col xs={24} md={12}>
              <Form.Item name="appearance" label="Внешний вид">
                <Input />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item name="promised_at" label="Срок (локально)">
                <Input type="datetime-local" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item name="discount" label="Скидка">
                <Input />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item name="estimate" label="Оценка">
                <Input />
              </Form.Item>
            </Col>
          </Row>
          <Button type="default" htmlType="submit" loading={updateOrder.isPending}>
            Сохранить реквизиты
          </Button>
        </Form>
      ) : null}
    </Card>
  );
}
