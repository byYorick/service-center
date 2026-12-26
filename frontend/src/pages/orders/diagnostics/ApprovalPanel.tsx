import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Space, Tag } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useTechnicalList, type Approval, type ApprovalWrite } from "@/api/hooks/useDiagnostics";
import { formatMoney } from "@/shared/money";
import { ApprovalEditor, type ApprovalAction } from "./ApprovalEditor";
import { CHANNELS, DECISIONS } from "./labels";

function channelLabel(row: Approval): string {
  if (row.channel_kind === "in_person" || row.channel_kind === "without_approval") {
    return CHANNELS[row.channel_kind];
  }
  if (!row.channel) return "—";
  const kind =
    row.channel_kind === "phone" || row.channel_kind === "social" ? CHANNELS[row.channel_kind] : "";
  return kind ? `${kind} · ${row.channel}` : row.channel;
}

export function ApprovalPanel({
  order,
  client,
  estimate,
  editable,
}: {
  order: number;
  client: number;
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
          {pending && (
            <Button type="primary" onClick={() => open("approved")}>
              Записать согласие
            </Button>
          )}
          <Button type={pending ? "default" : "primary"} onClick={() => open("requested")}>
            {pending ? "Записать новую смету" : "Запросить согласование"}
          </Button>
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
          { title: "Канал связи", render: (_, row) => channelLabel(row) },
          { title: "Комментарий", dataIndex: "comment" },
          { title: "Сотрудник", dataIndex: "author_name" },
          { title: "Дата", render: (_, row) => dayjs(row.created_at).format("DD.MM.YYYY HH:mm") },
        ]}
      />
      {action && (
        <ApprovalEditor
          order={order}
          clientId={client}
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
