import { Form, Input, Select, Switch } from "antd";
import type { ClientKind } from "@/api/types";
import { CLIENT_KIND_OPTIONS } from "@/shared/labels";

type Props = {
  kind?: ClientKind;
};

/** Общие поля формы клиента для справочника и быстрой приёмки. */
export function ClientFormFields({ kind }: Props) {
  const isOrganization = kind === "organization";
  return (
    <>
      <Form.Item name="kind" label="Вид" rules={[{ required: true, message: "Укажите вид" }]}>
        <Select options={CLIENT_KIND_OPTIONS} />
      </Form.Item>
      <Form.Item
        name="name"
        label={isOrganization ? "Наименование" : "ФИО"}
        rules={[{ required: true, message: "Укажите название" }]}
      >
        <Input />
      </Form.Item>
      <Form.Item name="phone" label="Телефон">
        <Input placeholder="+7…" />
      </Form.Item>
      <Form.Item name="email" label="Email">
        <Input />
      </Form.Item>
      {isOrganization ? (
        <>
          <Form.Item
            name="inn"
            label="ИНН"
            rules={[{ required: true, message: "Для организации укажите ИНН" }]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="legal_address" label="Юридический адрес">
            <Input.TextArea rows={2} />
          </Form.Item>
        </>
      ) : null}
      <Form.Item name="note" label="Комментарий">
        <Input.TextArea rows={2} />
      </Form.Item>
      <Form.Item name="is_active" label="Активен" valuePropName="checked">
        <Switch />
      </Form.Item>
    </>
  );
}
