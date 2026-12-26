import { Alert, Button, Form, Input, InputNumber, Space, Spin, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { getApiErrorDetail } from "@/api/errors";
import { useCompanySettings, useUpdateCompanySettings } from "@/api/hooks/useCompanySettings";
import type { CompanySettingsUpdate } from "@/api/types";
import { RoleGate } from "@/components/RoleGate";
import { applyApiFieldErrors } from "@/shared/form";
import { PERM_CHANGE_COMPANY_SETTINGS } from "@/shared/permissions";

export function CompanySettingsPage() {
  const settingsQuery = useCompanySettings();
  const updateSettings = useUpdateCompanySettings();
  const [form] = Form.useForm<CompanySettingsUpdate>();
  const settings = settingsQuery.data;

  if (settingsQuery.isLoading) {
    return (
      <Spin tip="Загрузка настроек…">
        <div style={{ padding: 48 }} />
      </Spin>
    );
  }

  if (settingsQuery.isError || !settings) {
    return (
      <Alert
        type="error"
        showIcon
        message={getApiErrorDetail(settingsQuery.error, "Не удалось загрузить настройки")}
      />
    );
  }

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Настройки организации
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Реквизиты попадут в документы при следующем формировании. Новая гарантия применяется к новым
        заказам. Срок в уже созданных заказах сохранится.
      </Typography.Paragraph>

      <RoleGate
        permission={PERM_CHANGE_COMPANY_SETTINGS}
        fallback={
          <Space direction="vertical">
            <Typography.Text strong>{settings.name}</Typography.Text>
            <Typography.Text>Телефон: {settings.phone || "—"}</Typography.Text>
            <Typography.Text>Адрес: {settings.address || "—"}</Typography.Text>
            <Typography.Text>
              Гарантия по умолчанию: {settings.default_warranty_days} дн.
            </Typography.Text>
            <Typography.Paragraph>
              Условия хранения — {settings.storage_terms || "—"}
            </Typography.Paragraph>
            <Typography.Paragraph>
              Обязательства по подмене — {settings.loaner_obligations_text || "—"}
            </Typography.Paragraph>
          </Space>
        }
      >
        <Form
          form={form}
          layout="vertical"
          key={settings.updated_at}
          style={{ maxWidth: 640 }}
          initialValues={{
            name: settings.name,
            phone: settings.phone,
            address: settings.address,
            storage_terms: settings.storage_terms,
            default_warranty_days: settings.default_warranty_days,
            loaner_obligations_text: settings.loaner_obligations_text,
          }}
          onFinish={async (values) => {
            try {
              if (updateSettings.isPending) return;
              const saved = await updateSettings.mutateAsync(values);
              form.setFieldsValue(saved);
              notification.success({ message: "Настройки сохранены" });
            } catch (error) {
              applyApiFieldErrors(form, error);
              notification.error({
                message: getApiErrorDetail(error, "Не удалось сохранить"),
              });
            }
          }}
        >
          <Form.Item
            name="name"
            label="Наименование"
            rules={[{ required: true, whitespace: true, message: "Укажите наименование" }]}
          >
            <Input maxLength={255} />
          </Form.Item>
          <Form.Item name="phone" label="Телефон">
            <Input maxLength={32} />
          </Form.Item>
          <Form.Item name="address" label="Адрес">
            <Input maxLength={512} />
          </Form.Item>
          <Form.Item
            name="default_warranty_days"
            label="Гарантия по умолчанию, дней"
            extra="0 — без гарантии"
            rules={[
              {
                required: true,
                type: "integer",
                min: 0,
                message: "Введите целое неотрицательное число дней",
              },
            ]}
          >
            <InputNumber changeOnBlur={false} min={0} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="storage_terms" label="Условия хранения">
            <Input.TextArea rows={4} />
          </Form.Item>
          <Form.Item name="loaner_obligations_text" label="Обязательства при выдаче подмены">
            <Input.TextArea rows={4} />
          </Form.Item>
          <Space wrap>
            <Button type="primary" htmlType="submit" loading={updateSettings.isPending}>
              Сохранить
            </Button>
            <Button disabled={updateSettings.isPending} onClick={() => form.resetFields()}>
              Отменить изменения
            </Button>
          </Space>
        </Form>
      </RoleGate>
    </Space>
  );
}
