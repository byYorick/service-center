import { Alert, Button, Form, Input, Modal, Space, Table, Tag } from "antd";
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
  const [action, setAction] = useState<{ decision: ApprovalWrite["decision"]; quote?: Approval }>();
  const decision = action?.decision;
  const [form] = Form.useForm<Pick<ApprovalWrite, "amount" | "comment">>();
  const approvals = useTechnicalList(order, "approvals", page);
  const save = useWriteTechnical(order);
  const latest = page === 1 ? approvals.data?.results[0] : undefined;
  const pending = latest?.decision === "requested";
  function open(next: ApprovalWrite["decision"]) {
    form.setFieldsValue({ amount: estimate, comment: "" });
    setAction({ decision: next, quote: next === "requested" ? undefined : latest });
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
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
        scroll={{ x: 650 }}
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
      <Modal
        title={decision ? DECISIONS[decision] : "Согласование"}
        open={Boolean(decision)}
        onCancel={() => {
          if (!save.isPending) setAction(undefined);
        }}
        onOk={() => form.submit()}
        okText="Сохранить"
        cancelText="Отмена"
        confirmLoading={save.isPending}
      >
        {action?.quote?.amount != null && (
          <Alert
            message={`Сумма сметы ${formatMoney(action.quote.amount)}`}
            type="info"
            style={{ marginBottom: 16 }}
          />
        )}
        <Form
          form={form}
          layout="vertical"
          onFinish={async ({ amount, comment }) => {
            if (!decision) return;
            try {
              await save.mutateAsync({
                type: "approval",
                data: {
                  decision,
                  comment,
                  amount: decision === "requested" ? amount || null : undefined,
                  quote_id: action?.quote?.id,
                },
              });
              setPage(1);
              setAction(undefined);
            } catch (error) {
              notification.error({
                message: getApiErrorDetail(error, "Не удалось записать согласование"),
              });
            }
          }}
        >
          {decision === "requested" && (
            <Form.Item name="amount" label="Сумма сметы, ₽">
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
    </Space>
  );
}
