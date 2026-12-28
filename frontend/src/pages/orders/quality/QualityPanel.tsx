import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Card, Descriptions, Pagination, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useQualityProtocols, type QualityProtocol } from "@/api/hooks/useQuality";
import type { RepairOrder } from "@/api/types";
import { PrintDocumentButton } from "@/components/PrintDocumentButton";
import { PublishCaseForm } from "@/pages/knowledge/PublishCaseForm";
import { ProtocolForm } from "./ProtocolForm";
import { TemplateForm } from "./TemplateForm";

const RESULT_LABELS = { pass: "Пройдено", fail: "Не пройдено", not_applicable: "Неприменимо" };

function ProtocolCard({ protocol }: { protocol: QualityProtocol }) {
  const checks = protocol.template_snapshot.items.map((item) => ({
    ...item,
    result: protocol.results.find((row) => row.item_code === item.code),
  }));
  return (
    <Card
      title={`Протокол №${protocol.id}`}
      size="small"
      extra={
        <PrintDocumentButton
          documentType="technical_conclusion"
          objectId={protocol.id}
          label="Заключение PDF"
        />
      }
    >
      <Descriptions column={{ xs: 1, sm: 2 }} size="small">
        <Descriptions.Item label="Итог">
          <Tag color={protocol.outcome === "pass" ? "success" : "error"}>
            {RESULT_LABELS[protocol.outcome]}
          </Tag>
        </Descriptions.Item>
        <Descriptions.Item label="Автор">{protocol.author_name}</Descriptions.Item>
        <Descriptions.Item label="Шаблон">
          {protocol.template_snapshot.name} · версия {protocol.template_snapshot.version}
        </Descriptions.Item>
        <Descriptions.Item label="Дата">
          {dayjs(protocol.created_at).format("DD.MM.YYYY HH:mm")}
        </Descriptions.Item>
      </Descriptions>
      <Table
        rowKey="code"
        dataSource={checks}
        size="small"
        pagination={false}
        columns={[
          { title: "Испытание", dataIndex: "label" },
          {
            title: "Результат",
            render: (_, row) => (row.result ? RESULT_LABELS[row.result.status] : "Не проведено"),
          },
          {
            title: "Режим и нагрузка",
            render: (_, row) =>
              [
                row.result?.mode,
                row.result?.load,
                row.result?.duration_seconds != null ? `${row.result.duration_seconds} с` : null,
              ]
                .filter(Boolean)
                .join(" · ") || "—",
          },
          {
            title: "Измерено",
            render: (_, row) =>
              row.result?.measured == null
                ? "—"
                : `${row.result.measured} ${row.result.unit ?? ""}`,
          },
          {
            title: "Примечание",
            render: (_, row) =>
              [row.result?.note, row.result?.exception_reason].filter(Boolean).join(" · ") || "—",
          },
        ]}
      />
    </Card>
  );
}

export function QualityPanel({
  order,
  canTest,
  admin,
}: {
  order: RepairOrder;
  canTest: boolean;
  admin: boolean;
}) {
  const [page, setPage] = useState(1);
  const [form, setForm] = useState<"protocol" | "template" | "case">();
  const protocols = useQualityProtocols(order.id, page);
  const eligible =
    order.status === "issued" &&
    order.closure_type === "repair" &&
    page === 1 &&
    protocols.data?.results[0]?.outcome === "pass";
  const testing = canTest && order.status === "quality_check";
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        {testing && form !== "protocol" && (
          <Button type="primary" onClick={() => setForm("protocol")}>
            Новый протокол
          </Button>
        )}
        {admin && !order.is_readonly && (
          <Button onClick={() => setForm("template")}>Новая версия шаблона</Button>
        )}
        {admin && eligible && (
          <Button onClick={() => setForm("case")}>Опубликовать случай ремонта</Button>
        )}
      </Space>
      {form === "protocol" && testing && (
        <ProtocolForm
          order={order.id}
          canApproveException={admin}
          close={() => {
            setPage(1);
            setForm(undefined);
          }}
        />
      )}
      {protocols.error && <Alert type="error" message={getApiErrorDetail(protocols.error)} />}
      {protocols.data?.count === 0 && form !== "protocol" && (
        <Typography.Text type="secondary">Протоколов испытаний пока нет</Typography.Text>
      )}
      {protocols.data?.results.map((protocol) => (
        <ProtocolCard key={protocol.id} protocol={protocol} />
      ))}
      <Pagination
        current={page}
        total={protocols.data?.count}
        pageSize={25}
        onChange={setPage}
        showSizeChanger={false}
        hideOnSinglePage
      />
      {form === "template" && <TemplateForm close={() => setForm(undefined)} />}
      {form === "case" && <PublishCaseForm order={order.id} close={() => setForm(undefined)} />}
    </Space>
  );
}
