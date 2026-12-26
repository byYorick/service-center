import { Button, Card, Descriptions, Form, Modal, Space } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useUpdateOrderEquipment, type OrderEquipmentWrite } from "@/api/hooks/useEquipment";
import type { RepairOrder } from "@/api/types";
import { getApiErrorDetail } from "@/api/errors";
import { notification } from "@/shared/feedback";
import { useAuth } from "@/auth/useAuth";
import { PERM_CHANGE_DEVICE } from "@/shared/permissions";
import { BoardMapDialog } from "./BoardMapDialog";
import { EquipmentSelect } from "./EquipmentSelect";

export function OrderEquipmentPanel({
  order,
  editable,
}: {
  order: RepairOrder;
  editable: boolean;
}) {
  const { hasPermission } = useAuth();
  const [map, setMap] = useState(false);
  const [open, setOpen] = useState(false);
  const [form] = Form.useForm<OrderEquipmentWrite>();
  const model = Form.useWatch("equipment_model", form);
  const revision = Form.useWatch("equipment_revision", form);
  const location = Form.useWatch("device_location", form);
  const update = useUpdateOrderEquipment(order.id);
  const details = (
    [
      ["Модель по каталогу", order.equipment_model_name],
      ["Ревизия", order.equipment_revision_code],
      ["Плата", order.board_pcb_code],
      ["Код ошибки", order.fault_code_label],
      ["Место хранения при ремонте", order.device_location_code],
    ] as const
  ).filter(([, value]) => value);
  return (
    <Card
      title="Оборудование в ремонте"
      size="small"
      extra={editable && <Button onClick={() => setOpen(true)}>Уточнить оборудование</Button>}
    >
      {details.length > 0 && (
        <Descriptions
          column={{ xs: 1, sm: 2 }}
          size="small"
          items={details.map(([label, value]) => ({ key: label, label, children: value }))}
        />
      )}
      <Space wrap>
        <Link to="/equipment" target="_blank">
          Каталог оборудования
        </Link>
        {order.board_revision != null && (
          <Button type="link" onClick={() => setMap(true)}>
            Карта платы
          </Button>
        )}
        {map && order.board_revision != null && (
          <BoardMapDialog
            board={order.board_revision}
            order={order.id}
            editable={hasPermission(PERM_CHANGE_DEVICE)}
            close={() => setMap(false)}
          />
        )}
        <Link to={`/orders?device=${order.device}`}>История устройства</Link>
        {order.equipment_revision != null && (
          <Link to={`/orders?equipment_revision=${order.equipment_revision}`}>История ревизии</Link>
        )}
      </Space>
      <Modal
        title="Уточнить оборудование"
        open={open}
        onCancel={() => {
          if (!update.isPending) setOpen(false);
        }}
        onOk={() => form.submit()}
        okText="Сохранить"
        cancelText="Отмена"
        confirmLoading={update.isPending}
        destroyOnHidden
      >
        <Form<OrderEquipmentWrite>
          form={form}
          layout="vertical"
          preserve={false}
          initialValues={{
            equipment_model: order.equipment_model,
            equipment_revision: order.equipment_revision,
            board_revision: order.board_revision,
            fault_code: order.fault_code,
            device_location: order.device_location,
          }}
          onValuesChange={(changed) => {
            if ("equipment_model" in changed) {
              form.setFieldsValue({
                equipment_revision: null,
                board_revision: null,
                fault_code: null,
              });
            } else if ("equipment_revision" in changed) {
              form.setFieldsValue({ board_revision: null, fault_code: null });
            }
          }}
          onFinish={async (values) => {
            try {
              await update.mutateAsync(values);
              setOpen(false);
            } catch (error) {
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить оборудование"),
              });
            }
          }}
        >
          <p>
            Уточнение относится к этому заказу. При смене модели или ревизии проверьте плату и код
            ошибки заново.
          </p>
          <Form.Item name="equipment_model" label="Модель по каталогу">
            <EquipmentSelect path="equipment-models" />
          </Form.Item>
          <Form.Item name="equipment_revision" label="Ревизия">
            <EquipmentSelect
              path="equipment-revisions"
              disabled={!model}
              filters={{ equipment_model: model ?? undefined }}
              placeholder="Ревизия неизвестна"
            />
          </Form.Item>
          <Form.Item name="board_revision" label="Плата">
            <EquipmentSelect
              path="board-revisions"
              disabled={!revision}
              filters={{ equipment_revision: revision ?? undefined }}
            />
          </Form.Item>
          <Form.Item name="fault_code" label="Код ошибки">
            <EquipmentSelect
              path="fault-codes"
              disabled={!model}
              filters={{ equipment_model: model ?? undefined, applies_to: revision ?? 0 }}
            />
          </Form.Item>
          <Form.Item name="device_location" label="Место хранения">
            <EquipmentSelect
              path="orders/device-locations"
              selectedLabel={
                location === order.device_location ? order.device_location_code : undefined
              }
            />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
