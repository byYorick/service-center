import { Form, Input, Switch } from "antd";
import { EntitySelect } from "@/components/EntitySelect";

type Props = {
  clientId: number;
  /** В быстрой приёмке достаточно обязательного типа. */
  showActive?: boolean;
};

/** Общие поля формы оборудования для карточки клиента и быстрой приёмки. */
export function DeviceFormFields({ clientId, showActive = true }: Props) {
  return (
    <>
      <Form.Item name="kind" label="Тип" rules={[{ required: true, message: "Укажите тип" }]}>
        <Input placeholder="Ноутбук, принтер…" autoFocus />
      </Form.Item>
      <Form.Item name="brand" label="Бренд">
        <Input />
      </Form.Item>
      <Form.Item name="model" label="Модель">
        <Input />
      </Form.Item>
      <Form.Item name="serial_number" label="Серийный номер">
        <Input />
      </Form.Item>
      <Form.Item name="site_id" label="Объект эксплуатации">
        <EntitySelect
          entity="warehouse"
          params={{ client: clientId, kind: "client" }}
          placeholder="Склад клиента"
        />
      </Form.Item>
      <Form.Item name="note" label="Комментарий">
        <Input.TextArea rows={2} />
      </Form.Item>
      {showActive ? (
        <Form.Item name="is_active" label="Активен" valuePropName="checked">
          <Switch />
        </Form.Item>
      ) : null}
    </>
  );
}
