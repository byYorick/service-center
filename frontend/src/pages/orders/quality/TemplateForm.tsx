import { Button, Checkbox, Col, Form, Input, Modal, Row } from "antd";
import { getApiErrorDetail } from "@/api/errors";
import { usePublishTemplate, type TemplateWrite } from "@/api/hooks/useQuality";
import { notification } from "@/shared/feedback";

export function TemplateForm({ close }: { close: () => void }) {
  const [form] = Form.useForm<TemplateWrite>();
  const save = usePublishTemplate();
  return (
    <Modal
      title="Опубликовать версию шаблона"
      open
      width={700}
      onCancel={() => {
        if (!save.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Опубликовать"
      cancelText="Отмена"
      confirmLoading={save.isPending}
    >
      <Form<TemplateWrite>
        form={form}
        layout="vertical"
        initialValues={{ items: [{ required: true }] }}
        onFinish={async (values) => {
          try {
            await save.mutateAsync(values);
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
          extra="Укажите вид из карточки оборудования. Пустое поле делает шаблон общим."
        >
          <Input maxLength={128} />
        </Form.Item>
        <Form.List name="items">
          {(fields, { add, remove }) => (
            <>
              {fields.map((row) => (
                <Row key={row.key} gutter={8} align="middle">
                  <Col xs={8} sm={5}>
                    <Form.Item
                      name={[row.name, "code"]}
                      label="Код пункта"
                      rules={[{ required: true, pattern: /^[A-Za-z0-9_-]+$/ }]}
                    >
                      <Input maxLength={48} />
                    </Form.Item>
                  </Col>
                  <Col xs={16} sm={10}>
                    <Form.Item
                      name={[row.name, "label"]}
                      label="Испытание"
                      rules={[{ required: true, whitespace: true }]}
                    >
                      <Input maxLength={128} />
                    </Form.Item>
                  </Col>
                  <Col xs={16} sm={5}>
                    <Form.Item name={[row.name, "required"]} valuePropName="checked">
                      <Checkbox>Обязательное</Checkbox>
                    </Form.Item>
                    <Form.Item name={[row.name, "needs_measurement"]} valuePropName="checked">
                      <Checkbox>Измерение</Checkbox>
                    </Form.Item>
                    <Form.Item name={[row.name, "needs_mode"]} valuePropName="checked">
                      <Checkbox>Режим</Checkbox>
                    </Form.Item>
                    <Form.Item name={[row.name, "needs_load"]} valuePropName="checked">
                      <Checkbox>Нагрузка</Checkbox>
                    </Form.Item>
                    <Form.Item name={[row.name, "needs_duration"]} valuePropName="checked">
                      <Checkbox>Длительность</Checkbox>
                    </Form.Item>
                  </Col>
                  <Col xs={8} sm={4}>
                    <Button
                      type="link"
                      disabled={fields.length === 1}
                      onClick={() => remove(row.name)}
                    >
                      Убрать
                    </Button>
                  </Col>
                </Row>
              ))}
              <Button onClick={() => add({ required: true })} disabled={fields.length >= 30}>
                Добавить испытание
              </Button>
            </>
          )}
        </Form.List>
      </Form>
    </Modal>
  );
}
