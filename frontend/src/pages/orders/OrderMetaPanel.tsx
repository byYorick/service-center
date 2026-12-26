import { Button, Card, Col, DatePicker, Descriptions, Form, Input, Row, Select } from "antd";
import { notification } from "@/shared/feedback";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import { getApiErrorDetail } from "@/api/errors";
import { useAssignTechnician, useTechnicians, useUpdateOrder } from "@/api/hooks/useOrders";
import type { OrderUrgency, RepairOrder } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { applyApiFieldErrors } from "@/shared/form";
import { ORDER_URGENCY_LABELS, ORDER_URGENCY_OPTIONS } from "@/shared/labels";

type MetaFormValues = {
  defect_declared: string;
  diagnosis: string;
  completeness: string;
  appearance: string;
  urgency: OrderUrgency;
  promised_at?: Dayjs | null;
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
      title="Данные приёмки"
      extra={
        !readonly && (
          <Button onClick={() => setEditing(!editing)}>{editing ? "Свернуть" : "Изменить"}</Button>
        )
      }
      size="small"
    >
      <Descriptions column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }} size="small">
        <Descriptions.Item label="Принят">
          {dayjs(order.accepted_at).format("DD.MM.YYYY HH:mm")}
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
        {order.diagnosis && (
          <Descriptions.Item label="Диагноз" span={2}>
            {order.diagnosis}
          </Descriptions.Item>
        )}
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
            defect_declared: order.defect_declared,
            diagnosis: order.diagnosis,
            completeness: order.completeness,
            appearance: order.appearance,
            urgency: order.urgency,
            promised_at: order.promised_at ? dayjs(order.promised_at) : undefined,
            discount: order.discount,
            estimate: order.estimate ?? undefined,
          }}
          onFinish={async (values) => {
            try {
              // Соседние разделы могут обновить заказ, пока открыта эта форма.
              const changes = metaForm.getFieldsValue({ filter: (field) => field.touched });
              if ("promised_at" in changes)
                changes.promised_at = values.promised_at ? values.promised_at.toISOString() : null;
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
          <Form.Item name="defect_declared" label="Неисправность со слов клиента">
            <Input.TextArea rows={2} />
          </Form.Item>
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
              <Form.Item name="promised_at" label="Обещанный срок">
                <DatePicker
                  style={{ width: "100%" }}
                  showTime={{ format: "HH:mm" }}
                  format="DD.MM.YYYY HH:mm"
                  placeholder="Дата и время"
                />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item
                name="discount"
                label="Скидка"
                rules={[
                  {
                    pattern: /^\d{1,10}([.,]\d{1,2})?$/,
                    message: "Укажите сумму с точностью до копеек",
                  },
                ]}
              >
                <Input inputMode="decimal" suffix="₽" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item
                name="estimate"
                label="Оценка"
                rules={[
                  {
                    pattern: /^\d{1,10}([.,]\d{1,2})?$/,
                    message: "Укажите сумму с точностью до копеек",
                  },
                ]}
              >
                <Input inputMode="decimal" suffix="₽" />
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
