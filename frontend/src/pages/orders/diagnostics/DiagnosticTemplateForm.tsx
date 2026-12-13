import { Form, Input, Modal } from "antd";
import { getApiErrorDetail } from "@/api/errors";
import {
  usePublishDiagnosticTemplate,
  type DiagnosticTemplateWrite,
} from "@/api/hooks/useDiagnostics";
import { notification } from "@/shared/feedback";

export function DiagnosticTemplateForm({ order, close }: { order: number; close: () => void }) {
  const [form] = Form.useForm<DiagnosticTemplateWrite>();
  const publish = usePublishDiagnosticTemplate(order);
  return (
    <Modal
      title="Опубликовать версию шаблона диагностики"
      open
      onCancel={close}
      okText="Опубликовать"
      cancelText="Отмена"
      onOk={() => form.submit()}
      confirmLoading={publish.isPending}
    >
      <Form<DiagnosticTemplateWrite>
        form={form}
        layout="vertical"
        onFinish={async (values) => {
          try {
            await publish.mutateAsync(values);
            close();
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось опубликовать шаблон"),
            });
          }
        }}
      >
        <Form.Item
          name="code"
          label="Код шаблона"
          rules={[{ required: true, pattern: /^[A-Za-z0-9_-]+$/ }]}
        >
          <Input maxLength={48} />
        </Form.Item>
        <Form.Item name="name" label="Название" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={128} />
        </Form.Item>
        <Form.Item
          name="equipment_kind"
          label="Вид оборудования"
          extra="Укажите вид из карточки. Пустое поле делает шаблон общим."
        >
          <Input maxLength={128} />
        </Form.Item>
        <Form.Item name="check_type" label="Тип проверки">
          <Input maxLength={128} />
        </Form.Item>
        <Form.Item name="conditions" label="Условия и режим">
          <Input.TextArea maxLength={500} />
        </Form.Item>
        <Form.Item name="reference" label="Источник ожидаемых значений">
          <Input maxLength={500} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
