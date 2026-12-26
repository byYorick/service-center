import { Alert, Form, Input, Modal } from "antd";
import Decimal from "decimal.js";
import { useCreateWriteOff } from "@/api/hooks/useLots";
import type { StorageLocation, LocationContents } from "@/api/hooks/useStorageLocations";
import { getApiErrorDetail } from "@/api/errors";
import { notification } from "@/shared/feedback";
import { formatQuantity } from "@/shared/quantity";
import { decimalInput, quantityRules } from "./stockInput";

export function DefectDialog({
  location,
  row,
  onClose,
}: {
  location: StorageLocation;
  row: LocationContents;
  onClose: () => void;
}) {
  const writeOff = useCreateWriteOff();
  const [form] = Form.useForm<{ quantity: string; reason: string }>();
  return (
    <Modal
      open
      title="Списание брака"
      okText="Списать брак"
      okButtonProps={{ danger: true }}
      confirmLoading={writeOff.isPending}
      cancelText="Отмена"
      onCancel={() => {
        if (!writeOff.isPending) onClose();
      }}
      onOk={() => form.submit()}
    >
      <Form
        layout="vertical"
        form={form}
        onFinish={async ({ quantity, reason }) => {
          try {
            await writeOff.mutateAsync({
              warehouse: location.warehouse,
              location: location.id,
              owner: row.owner_id,
              allocations: [{ lot: row.lot_id, quantity }],
              reason: "Брак: " + reason.trim(),
            });
            notification.success({ message: "Брак списан" });
            onClose();
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось списать брак") });
          }
        }}
      >
        <p style={{ overflowWrap: "anywhere" }}>
          {row.article} · {row.name} · {row.barcode}
        </p>
        <p>
          {location.warehouse_name} / {location.code} · {row.owner_name || "Сервис"} · Остаток{" "}
          {formatQuantity(row.quantity)}
        </p>
        <Alert
          type="warning"
          message="После подтверждения остаток уменьшится. Если результат проверки ещё неизвестен, оставьте деталь в карантине."
        />
        <Form.Item
          name="quantity"
          label="Количество"
          normalize={decimalInput}
          rules={[
            ...quantityRules,
            {
              validator: async (_, v) => {
                if (v && /^\d+(\.\d+)?$/.test(v) && new Decimal(v).gt(row.quantity))
                  throw new Error("Превышен остаток по адресу");
              },
            },
          ]}
        >
          <Input inputMode="decimal" />
        </Form.Item>
        <Form.Item
          name="reason"
          label="Причина брака"
          rules={[{ required: true, whitespace: true, message: "Опишите дефект" }]}
        >
          <Input.TextArea
            rows={2}
            maxLength={994}
            placeholder="Например, короткое замыкание при проверке"
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
