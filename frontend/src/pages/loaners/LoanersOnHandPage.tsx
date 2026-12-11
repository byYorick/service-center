import { Alert, Button, Space, Statistic, Switch, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useLoanersOnHandReport } from "@/api/hooks/useLoaners";
import { useDownloadReportXlsx } from "@/api/hooks/useReports";
import type { LoanersOnHandLine } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import { notification } from "@/shared/feedback";
import { formatMoney } from "@/shared/money";

const FILTER_KEYS = ["overdue"];

export function LoanersOnHandPage() {
  const { params, apiParams, setPage, setOrdering, setFilter } = useDataTableParams({
    filterKeys: FILTER_KEYS,
  });
  const reportQuery = useLoanersOnHandReport(apiParams);
  const download = useDownloadReportXlsx();

  const downloadExcel = () =>
    download.mutate(
      { name: "loaners-on-hand", params: apiParams },
      {
        onError: (error) =>
          notification.error({
            message: getApiErrorDetail(error, "Не удалось выгрузить Excel"),
          }),
      },
    );

  const columns: ColumnsType<LoanersOnHandLine> = [
    {
      title: "Инв. №",
      dataIndex: "inventory_no",
      key: "inventory_no",
      render: (v: string, row) => <Link to={`/loaners/${row.item_id}`}>{v}</Link>,
    },
    {
      title: "Клиент",
      dataIndex: "client_name",
      key: "client_name",
      render: (v: string, row) => <Link to={`/clients/${row.client_id}`}>{v}</Link>,
    },
    {
      title: "Заказ",
      dataIndex: "order_number",
      key: "order_number",
      render: (v: string, row) => <Link to={`/orders/${row.order_id}`}>{v}</Link>,
    },
    {
      title: "Выдана",
      dataIndex: "issued_at",
      key: "issued_at",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Срок",
      dataIndex: "due_date",
      key: "due_date",
      render: (v: string) => dayjs(v).format("DD.MM.YYYY"),
    },
    {
      title: "Залог",
      dataIndex: "deposit_amount",
      key: "deposit_amount",
      render: (v: string) => formatMoney(v),
    },
    {
      title: "Просрочка",
      dataIndex: "overdue",
      key: "overdue",
      render: (v: boolean) => (v ? <Tag color="error">Да</Tag> : <Tag>Нет</Tag>),
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Space style={{ width: "100%", justifyContent: "space-between" }} wrap>
        <Typography.Title level={3} style={{ margin: 0 }}>
          Подмены на руках
        </Typography.Title>
        <Space wrap>
          <Button onClick={downloadExcel} loading={download.isPending}>
            Excel
          </Button>
          <Link to="/loaners">← К фонду</Link>
        </Space>
      </Space>

      {reportQuery.isError ? (
        <Alert
          type="warning"
          showIcon
          message="Отчёт временно недоступен"
          description={getApiErrorDetail(reportQuery.error, "Не удалось загрузить подмены")}
        />
      ) : (
        <Statistic
          title="Сумма залогов на руках"
          value={formatMoney(reportQuery.data?.deposits_total ?? "0.00")}
        />
      )}

      <DataTable<LoanersOnHandLine>
        columns={columns}
        dataSource={reportQuery.data?.results}
        rowKey="issue_id"
        loading={reportQuery.isFetching && !reportQuery.isError}
        error={reportQuery.isError ? undefined : reportQuery.error}
        total={reportQuery.data?.count ?? 0}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Нет подмен у клиентов"
        rowClassName={(row) => (row.overdue ? "loaner-row-overdue" : "")}
        toolbar={
          <Space>
            <Typography.Text type="secondary">Только просроченные</Typography.Text>
            <Switch
              checked={params.filters.overdue === "true"}
              onChange={(checked) => setFilter("overdue", checked ? "true" : null)}
            />
          </Space>
        }
      />
    </Space>
  );
}
