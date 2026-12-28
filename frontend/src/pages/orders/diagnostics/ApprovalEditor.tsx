import { PlusOutlined } from "@ant-design/icons";
import { Alert, Button, Form, Input, Modal, Radio, Space, Spin } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useClient } from "@/api/hooks/useClients";
import { useWriteTechnical, type Approval, type ApprovalWrite } from "@/api/hooks/useDiagnostics";
import type { Client } from "@/api/types";
import { RoleGate } from "@/components/RoleGate";
import { notification } from "@/shared/feedback";
import { formatMoney } from "@/shared/money";
import { PERM_CHANGE_CLIENT } from "@/shared/permissions";
import { ApprovalChannelModal } from "./ApprovalChannelModal";
import { CHANNELS, DECISIONS } from "./labels";

export type ApprovalAction = { decision: ApprovalWrite["decision"]; quote?: Approval };
type ChannelKind = ApprovalWrite["channel_kind"];
type ApprovalForm = Pick<ApprovalWrite, "amount" | "comment" | "channel_kind">;

function clientChannels(client: Client): { kind: ChannelKind; value: string }[] {
  const channels: { kind: ChannelKind; value: string }[] = [];
  if (client.skip_approval) channels.push({ kind: "without_approval", value: "" });
  if (client.phone) channels.push({ kind: "phone", value: client.phone });
  if (client.social) channels.push({ kind: "social", value: client.social });
  channels.push({ kind: "in_person", value: "" });
  return channels;
}

function channelCaption(kind: ChannelKind, value: string): string {
  return value ? `${CHANNELS[kind]} · ${value}` : CHANNELS[kind];
}

export function ApprovalEditor({
  order,
  clientId,
  estimate,
  action,
  close,
  saved,
}: {
  order: number;
  clientId: number;
  estimate: string | null;
  action: ApprovalAction;
  close: () => void;
  saved: () => void;
}) {
  const [form] = Form.useForm<ApprovalForm>();
  const [addingChannel, setAddingChannel] = useState(false);
  const save = useWriteTechnical(order);
  const clientQuery = useClient(clientId);
  const client = clientQuery.data;
  const channels = client ? clientChannels(client) : [];
  const missingContact = !!client && (!client.phone || !client.social);
  return (
    <>
      <Modal
        title={DECISIONS[action.decision]}
        open
        onCancel={() => {
          if (!save.isPending) close();
        }}
        onOk={() => form.submit()}
        okText="Сохранить"
        cancelText="Отмена"
        confirmLoading={save.isPending}
        okButtonProps={{ disabled: !channels.length || clientQuery.isLoading }}
      >
        {action.quote?.amount != null && (
          <Alert
            message={`Сумма сметы ${formatMoney(action.quote.amount)}`}
            type="info"
            style={{ marginBottom: 16 }}
          />
        )}
        {clientQuery.isLoading ? (
          <Spin />
        ) : clientQuery.isError || !client ? (
          <Alert
            type="error"
            showIcon
            message={getApiErrorDetail(clientQuery.error, "Не удалось загрузить клиента")}
          />
        ) : (
          <Form<ApprovalForm>
            form={form}
            name="orderApproval"
            layout="vertical"
            initialValues={{ amount: estimate, channel_kind: channels[0]?.kind }}
            onFinish={async ({ amount, comment, channel_kind }) => {
              try {
                await save.mutateAsync({
                  type: "approval",
                  data: {
                    decision: action.decision,
                    channel_kind,
                    comment: comment?.trim() ?? "",
                    amount:
                      action.decision === "requested"
                        ? amount?.trim().replace(",", ".") || null
                        : undefined,
                    quote_id: action.quote?.id,
                  },
                });
                saved();
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось записать согласование"),
                });
              }
            }}
          >
            <Form.Item label="Клиент">
              <Space wrap>
                <span>{client.name}</span>
                <Link to={`/clients/${client.id}`}>Карточка клиента</Link>
              </Space>
            </Form.Item>
            <Form.Item
              name="channel_kind"
              label={
                <Space>
                  <span>Канал связи</span>
                  {missingContact && (
                    <RoleGate permission={PERM_CHANGE_CLIENT}>
                      <Button
                        size="small"
                        icon={<PlusOutlined />}
                        aria-label="Добавить канал связи"
                        onClick={() => setAddingChannel(true)}
                      />
                    </RoleGate>
                  )}
                </Space>
              }
              rules={[{ required: true, message: "Выберите канал связи" }]}
            >
              <Radio.Group>
                <Space direction="vertical">
                  {channels.map((item) => (
                    <Radio key={item.kind} value={item.kind}>
                      {channelCaption(item.kind, item.value)}
                    </Radio>
                  ))}
                </Space>
              </Radio.Group>
            </Form.Item>
            {action.decision === "requested" && (
              <Form.Item
                name="amount"
                label="Сумма сметы, ₽"
                rules={[
                  {
                    pattern: /^\d{1,10}([.,]\d{1,2})?$/,
                    message: "Укажите сумму с точностью до копеек",
                  },
                ]}
              >
                <Input inputMode="decimal" />
              </Form.Item>
            )}
            <Form.Item name="comment" label="Комментарий">
              <Input.TextArea rows={3} maxLength={500} />
            </Form.Item>
          </Form>
        )}
      </Modal>
      {addingChannel && client && (
        <ApprovalChannelModal
          client={client}
          close={() => setAddingChannel(false)}
          saved={() => setAddingChannel(false)}
        />
      )}
    </>
  );
}
