import { DeviceMatches } from "./Matches";
import type { Device } from "@/api/types";
import { Form, Input, Switch } from "antd";
import { EntitySelect } from "@/components/EntitySelect";

import { EquipmentSelect } from "@/pages/equipment/EquipmentSelect";

type Props = {
  clientId: number;
  /** В быстрой приёмке достаточно обязательного типа. */
  showActive?: boolean;
  exclude?: number;
  onPick?: (device: Device) => void;
};

/** Общие поля формы оборудования для карточки клиента и быстрой приёмки. */
export function DeviceFormFields({ clientId, showActive = true, exclude, onPick }: Props) {
  const form = Form.useFormInstance();
  const model = Form.useWatch("equipment_model", form);
  return (
    <>
      <Form.Item
        name="kind"
        label="Тип"
        rules={[{ required: true, whitespace: true, message: "Укажите тип" }]}
      >
        <Input placeholder="Ноутбук, принтер…" autoFocus />
      </Form.Item>
      <Form.Item name="brand" label="Бренд">
        <Input />
      </Form.Item>
      <Form.Item name="model" label="Модель">
        <Input />
      </Form.Item>
      <Form.Item name="equipment_model" label="Модель по каталогу">
        <EquipmentSelect
          path="equipment-models"
          onChange={() => form.setFieldValue("equipment_revision", null)}
        />
      </Form.Item>
      <Form.Item name="equipment_revision" label="Ревизия оборудования">
        <EquipmentSelect
          path="equipment-revisions"
          disabled={!model}
          filters={{ equipment_model: model }}
          placeholder="Ревизия неизвестна"
        />
      </Form.Item>
      <Form.Item name="serial_number" label="Серийный номер">
        <Input />
      </Form.Item>
      <DeviceMatches clientId={clientId} exclude={exclude} onPick={onPick} />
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
