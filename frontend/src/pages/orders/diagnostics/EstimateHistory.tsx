import { Table } from "@/components/AdaptiveTable";
import { Alert, Card } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useTechnicalList } from "@/api/hooks/useDiagnostics";
import { formatMoney } from "@/shared/money";

function value(amount: string | null) {
  return amount == null ? "Без оценки" : formatMoney(amount);
}

export function EstimateHistory({ order }: { order: number }) {
  const [page, setPage] = useState(1);
  const changes = useTechnicalList(order, "estimate-changes", page);
  return (
    <Card title="История сметы" size="small">
      {changes.error && <Alert type="error" message={getApiErrorDetail(changes.error)} />}
      <Table
        rowKey="id"
        size="small"
        loading={changes.isFetching}
        dataSource={changes.data?.results}
        locale={{ emptyText: "Изменений сметы пока нет" }}
        pagination={{
          current: page,
          total: changes.data?.count,
          pageSize: 25,
          showSizeChanger: false,
          hideOnSinglePage: true,
          onChange: setPage,
        }}
        columns={[
          {
            title: "Было → стало",
            render: (_, row) => value(row.previous) + " → " + value(row.amount),
          },
          { title: "Сотрудник", dataIndex: "author_name" },
          { title: "Дата", render: (_, row) => dayjs(row.created_at).format("DD.MM.YYYY HH:mm") },
        ]}
      />
    </Card>
  );
}
