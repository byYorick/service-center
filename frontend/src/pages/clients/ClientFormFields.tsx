import { Form, Input, Select, Switch } from "antd";
import { ClientMatches } from "./Matches";
import type { Client, ClientKind } from "@/api/types";
import { CLIENT_KIND_OPTIONS } from "@/shared/labels";

type Props = {
  kind?: ClientKind;
  exclude?: number;
  onPick?: (client: Client) => void;
};

/** Общие поля формы клиента для справочника и быстрой приёмки. */
export function ClientFormFields({ kind, exclude, onPick }: Props) {
  const isOrganization = kind === "organization";
  return (
    <>
      <Form.Item name="kind" label="Вид" rules={[{ required: true, message: "Укажите вид" }]}>
        <Select options={CLIENT_KIND_OPTIONS} />
      </Form.Item>
      <Form.Item
        name="name"
        label={isOrganization ? "Наименование" : "ФИО"}
        rules={[{ required: true, whitespace: true, message: "Укажите название" }]}
      >
        <Input />
      </Form.Item>
      <Form.Item
        name="phone"
        label="Телефон"
        rules={[
          {
            pattern: /^(?=.*\d)[+()\d .-]+$/,
            message: "Укажите телефон с кодом города или оператора",
          },
        ]}
      >
        <Input type="tel" maxLength={32} placeholder="+7…" />
      </Form.Item>
      <Form.Item name="social" label="Аккаунт в соцсетях">
        <Input maxLength={255} placeholder="@ник, Telegram, VK…" />
      </Form.Item>
      <Form.Item
        name="email"
        label="Email"
        rules={[{ type: "email", message: "Проверьте адрес электронной почты" }]}
      >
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
      <ClientMatches exclude={exclude} onPick={onPick} />
      <Form.Item name="note" label="Комментарий">
        <Input.TextArea rows={2} />
      </Form.Item>
      <Form.Item name="skip_approval" label="Без согласования" valuePropName="checked">
        <Switch />
      </Form.Item>
      {!onPick && (
        <Form.Item name="is_active" label="Активен" valuePropName="checked">
          <Switch />
        </Form.Item>
      )}
    </>
  );
}
