import { Button, DatePicker, Select, Space, Tag, Typography } from "antd";
import { notification } from "@/shared/feedback";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { getApiErrorDetail } from "@/api/errors";
import { usePrintJobs, useRetryPrintJob } from "@/api/hooks/usePrinting";
import type { PrintJob, PrintJobStatus } from "@/api/types";
import { DataTable, useDataTableParams } from "@/components/DataTable";
import {
  LABEL_TEMPLATE_LABELS,
  LABEL_TEMPLATE_OPTIONS,
  PRINT_JOB_STATUS_LABELS,
  PRINT_JOB_STATUS_OPTIONS,
} from "@/shared/labels";

const FILTER_KEYS = ["status", "template", "date_from", "date_to"];

function statusColor(status: PrintJobStatus): string {
  switch (status) {
    case "printed":
      return "success";
    case "failed":
      return "error";
    default:
      return "processing";
  }
}

export function PrintJobsPage() {
  const { params, apiParams, resetFilters, setPage, setOrdering, setFilter, patchParams } =
    useDataTableParams({
      filterKeys: FILTER_KEYS,
    });
  const listQuery = usePrintJobs({
    ...apiParams,
    ordering: apiParams.ordering ?? "-created_at",
  });
  const retryJob = useRetryPrintJob();

  const columns: ColumnsType<PrintJob> = [
    {
      title: "Создано",
      dataIndex: "created_at",
      key: "created_at",
      sorter: true,
      width: 160,
      render: (value: string) => dayjs(value).format("DD.MM.YYYY HH:mm"),
    },
    {
      title: "Шаблон",
      dataIndex: "template",
      key: "template",
      render: (template: PrintJob["template"]) => LABEL_TEMPLATE_LABELS[template] ?? template,
    },
    {
      title: "Объект",
      dataIndex: "object_ref",
      key: "object_ref",
    },
    {
      title: "Копий",
      dataIndex: "copies",
      key: "copies",
      width: 80,
    },
    {
      title: "Статус",
      dataIndex: "status",
      key: "status",
      width: 120,
      render: (status: PrintJobStatus) => (
        <Tag color={statusColor(status)}>{PRINT_JOB_STATUS_LABELS[status] ?? status}</Tag>
      ),
    },
    {
      title: "Ошибка",
      dataIndex: "error",
      key: "error",

      render: (error: string) => error || "—",
    },
    {
      title: "",
      key: "actions",
      width: 120,
      render: (_, row) =>
        row.status === "failed" || row.status === "queued" ? (
          <Button
            type="link"
            disabled={retryJob.isPending}
            loading={retryJob.isPending && retryJob.variables === row.id}
            onClick={async () => {
              try {
                if (
                  !window.confirm(
                    "Проверьте выход ленты и размер рулона. Повторить только это задание?",
                  )
                )
                  return;
                const job = await retryJob.mutateAsync(row.id);
                if (job.status === "printed") {
                  notification.success({ message: "Повторное задание отправлено" });
                } else if (job.status === "failed") {
                  notification.warning({
                    message: "Повтор не удался",
                    description: job.error || "Принтер по-прежнему недоступен",
                  });
                } else {
                  notification.info({ message: `Статус: ${job.status}` });
                }
              } catch (error) {
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось повторить печать"),
                });
              }
            }}
          >
            Повторить
          </Button>
        ) : null,
    },
  ];

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Журнал печати
      </Typography.Title>
      <Typography.Paragraph type="secondary" style={{ marginTop: 0 }}>
        Задания этикеток. При ошибке принтера задание сохраняется и доступно для повтора (BR-42).
      </Typography.Paragraph>

      <DataTable<PrintJob>
        rowKey="id"
        columns={columns}
        dataSource={listQuery.data?.results}
        loading={listQuery.isLoading || listQuery.isFetching}
        error={listQuery.error}
        total={listQuery.data?.count}
        page={params.page}
        pageSize={params.pageSize}
        ordering={params.ordering ?? "-created_at"}
        onPageChange={setPage}
        onOrderingChange={setOrdering}
        emptyText="Заданий печати нет"
        emptyDescription="Напечатайте этикетку из карточки объекта"
        toolbar={
          <Space wrap style={{ marginBottom: 16 }}>
            <Select
              allowClear
              placeholder="Статус"
              style={{ width: 160 }}
              options={PRINT_JOB_STATUS_OPTIONS}
              value={params.filters.status}
              onChange={(value) => setFilter("status", value ?? null)}
            />
            <Select
              allowClear
              placeholder="Шаблон"
              style={{ width: 200 }}
              options={LABEL_TEMPLATE_OPTIONS}
              value={params.filters.template}
              onChange={(value) => setFilter("template", value ?? null)}
            />
            <DatePicker.RangePicker
              allowClear
              format="DD.MM.YYYY"
              value={
                params.filters.date_from && params.filters.date_to
                  ? [dayjs(params.filters.date_from), dayjs(params.filters.date_to)]
                  : null
              }
              onChange={(range) => {
                if (!range || !range[0] || !range[1]) {
                  patchParams({
                    filters: { date_from: null, date_to: null },
                    page: 1,
                  });
                  return;
                }
                patchParams({
                  filters: {
                    date_from: range[0].format("YYYY-MM-DD"),
                    date_to: range[1].format("YYYY-MM-DD"),
                  },
                  page: 1,
                });
              }}
            />
            <Button onClick={resetFilters}>Сбросить</Button>
          </Space>
        }
      />
    </Space>
  );
}
