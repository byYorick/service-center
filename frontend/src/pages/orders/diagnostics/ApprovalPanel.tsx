import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Form, Input, Modal, Space, Tag } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  useTechnicalList,
  useWriteTechnical,
  type Approval,
  type ApprovalWrite,
} from "@/api/hooks/useDiagnostics";
import { notification } from "@/shared/feedback";
import { formatMoney } from "@/shared/money";
import { DECISIONS } from "./labels";

type ApprovalAction = { decision: ApprovalWrite["decision"]; quote?: Approval };

function ApprovalEditor({
  order,
  estimate,
  action,
  close,
  saved,
}: {
  order: number;
  estimate: string | null;
  action: ApprovalAction;
  close: () => void;
  saved: () => void;
}) {
  const [form] = Form.useForm<Pick<ApprovalWrite, "amount" | "comment">>();
  const save = useWriteTechnical(order);
  return (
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
    >
      {action.quote?.amount != null && (
        <Alert
          message={`Сумма сметы ${formatMoney(action.quote.amount)}`}
          type="info"
          style={{ marginBottom: 16 }}
        />
      )}
      <Form<Pick<ApprovalWrite, "amount" | "comment">>
        form={form}
        name="orderApproval"
        layout="vertical"
        initialValues={{ amount: estimate }}
        onFinish={async ({ amount, comment }) => {
          try {
            await save.mutateAsync({
              type: "approval",
              data: {
                decision: action.decision,
                comment,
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
        <Form.Item
          name="comment"
          label="Канал связи и комментарий"
          rules={[{ required: true, whitespace: true }]}
        >
          <Input.TextArea rows={3} maxLength={500} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function ApprovalPanel({
  order,
  estimate,
  editable,
}: {
  order: number;
  estimate: string | null;
  editable: boolean;
}) {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState<ApprovalAction>();
  const approvals = useTechnicalList(order, "approvals", page);
  const latest = useTechnicalList(order, "approvals", 1).data?.results[0];
  const changed = !!latest && (latest.outdated || latest.amount !== estimate);
  const pending = !changed && latest?.decision === "requested";
  function open(decision: ApprovalWrite["decision"]) {
    setAction({ decision, quote: decision === "requested" ? undefined : latest });
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {changed && (
        <Alert
          type="warning"
          showIcon
          message="Смета менялась. Отправьте актуальную смету на согласование."
        />
      )}
      {editable && (
        <Space wrap>
          <Button type="primary" onClick={() => open("requested")}>
            {pending ? "Записать новую смету" : "Запросить согласование"}
          </Button>
          {pending && <Button onClick={() => open("approved")}>Записать согласие</Button>}
          {pending && <Button onClick={() => open("declined")}>Записать отказ</Button>}
        </Space>
      )}
      {approvals.error && <Alert type="error" message={getApiErrorDetail(approvals.error)} />}
      <Table<Approval>
        rowKey="id"
        size="small"
        dataSource={approvals.data?.results}
        loading={approvals.isFetching}
        locale={{ emptyText: "Согласований пока нет" }}
        pagination={{
          current: page,
          total: approvals.data?.count,
          pageSize: 25,
          showSizeChanger: false,
          onChange: setPage,
        }}
        columns={[
          { title: "Решение", render: (_, row) => <Tag>{DECISIONS[row.decision]}</Tag> },
          {
            title: "Сумма",
            render: (_, row) => (row.amount == null ? "—" : formatMoney(row.amount)),
          },
          { title: "Комментарий", dataIndex: "comment" },
          { title: "Сотрудник", dataIndex: "author_name" },
          { title: "Дата", render: (_, row) => dayjs(row.created_at).format("DD.MM.YYYY HH:mm") },
        ]}
      />
      {action && (
        <ApprovalEditor
          order={order}
          estimate={estimate}
          action={action}
          close={() => setAction(undefined)}
          saved={() => {
            setPage(1);
            setAction(undefined);
          }}
        />
      )}
    </Space>
  );
}
