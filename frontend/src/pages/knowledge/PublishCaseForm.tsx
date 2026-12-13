import { Checkbox, Form, Input, Modal } from "antd";
import { getApiErrorDetail } from "@/api/errors";
import { usePublishRepairCase, type RepairCaseWrite } from "@/api/hooks/useQuality";
import { EntitySelect } from "@/components/EntitySelect";
import { notification } from "@/shared/feedback";

export function PublishCaseForm({ order, close }: { order: number; close: () => void }) {
  const [form] = Form.useForm<RepairCaseWrite>();
  const publish = usePublishRepairCase(order);
  return (
    <Modal
      title="Опубликовать случай ремонта"
      open
      width={640}
      onCancel={() => {
        if (!publish.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Опубликовать"
      cancelText="Отмена"
      confirmLoading={publish.isPending}
    >
      <Form<RepairCaseWrite>
        form={form}
        layout="vertical"
        onFinish={async (values) => {
          try {
            await publish.mutateAsync(values);
            notification.success({ message: "Случай ремонта опубликован" });
            close();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось опубликовать случай"),
            });
          }
        }}
      >
        <Form.Item name="symptom" label="Симптом" rules={[{ required: true, whitespace: true }]}>
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
        <Form.Item
          name="cause"
          label="Подтверждённая причина"
          rules={[{ required: true, whitespace: true }]}
        >
          <Input.TextArea rows={2} maxLength={1000} />
        </Form.Item>
        <Form.Item name="action" label="Решение" rules={[{ required: true, whitespace: true }]}>
          <Input.TextArea rows={2} maxLength={1500} />
        </Form.Item>
        <Form.Item name="outcome" label="Результат" rules={[{ required: true, whitespace: true }]}>
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
        <Form.Item name="part" label="Компонент из ремонта">
          <EntitySelect entity="part" />
        </Form.Item>
        <Form.Item
          name="confirmed_anonymized"
          valuePropName="checked"
          rules={[
            {
              validator: (_, value) =>
                value
                  ? Promise.resolve()
                  : Promise.reject(new Error("Подтвердите проверку текста")),
            },
          ]}
        >
          <Checkbox>Проверено, в тексте отсутствуют данные клиента и серийный номер</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}
