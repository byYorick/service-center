import { Form, Input, Modal } from "antd";
import { getApiErrorDetail } from "@/api/errors";
import { useUpdateClient } from "@/api/hooks/useClients";
import type { Client } from "@/api/types";
import { notification } from "@/shared/feedback";
import { applyApiFieldErrors } from "@/shared/form";

type ChannelForm = {
  phone?: string;
  social?: string;
};

export function ApprovalChannelModal({
  client,
  close,
  saved,
}: {
  client: Client;
  close: () => void;
  saved: () => void;
}) {
  const [form] = Form.useForm<ChannelForm>();
  const updateClient = useUpdateClient();
  return (
    <Modal
      title="Канал связи"
      open
      onCancel={() => {
        if (!updateClient.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Сохранить"
      cancelText="Отмена"
      confirmLoading={updateClient.isPending}
      destroyOnHidden
    >
      <Form<ChannelForm>
        form={form}
        name="approvalChannel"
        layout="vertical"
        initialValues={{ phone: client.phone, social: client.social }}
        onFinish={async ({ phone, social }) => {
          try {
            await updateClient.mutateAsync({
              id: client.id,
              phone: phone?.trim() ?? "",
              social: social?.trim() ?? "",
            });
            notification.success({ message: "Канал связи сохранён в карточке клиента" });
            saved();
          } catch (error) {
            applyApiFieldErrors(form, error);
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить канал связи"),
            });
          }
        }}
      >
        <Form.Item
          name="phone"
          label="Телефон"
          dependencies={["social"]}
          rules={[
            {
              pattern: /^(?=.*\d)[+()\d .-]+$/,
              message: "Укажите телефон с кодом города или оператора",
            },
            ({ getFieldValue }) => ({
              validator: async (_, value) => {
                if ((value ?? "").trim() || (getFieldValue("social") ?? "").trim()) return;
                throw new Error("Укажите телефон или аккаунт в соцсетях");
              },
            }),
          ]}
        >
          <Input type="tel" maxLength={32} placeholder="+7…" />
        </Form.Item>
        <Form.Item name="social" label="Аккаунт в соцсетях">
          <Input maxLength={255} placeholder="@ник, Telegram, VK…" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
