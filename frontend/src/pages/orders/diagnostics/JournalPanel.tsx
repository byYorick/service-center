import { Alert, Button, Card, Descriptions, Modal, Pagination, Space, Tag, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";
import { AttachmentPanel } from "./AttachmentPanel";
import { getApiErrorDetail } from "@/api/errors";
import {
  uploadOrderAttachment,
  useDiagnosticVersions,
  useTechnicalList,
  type Diagnostic,
} from "@/api/hooks/useDiagnostics";
import { CaptureBar } from "@/components/MediaCapture/CaptureBar";
import { notification } from "@/shared/feedback";
import { useQueryClient } from "@tanstack/react-query";
import { keys } from "@/api/keys";
import { JournalEditor } from "./JournalEditor";
import { DiagnosticTemplateForm } from "./DiagnosticTemplateForm";
import { ENTRY_KINDS, RESULTS } from "./labels";
import { useAuth } from "@/auth/useAuth";

function RevisionDetails({ revision }: { revision: Diagnostic }) {
  const fields: [string, React.ReactNode][] = [
    ["Блок платы", revision.functional_block],
    ["Позиция", revision.position],
    [
      "Компонент",
      revision.part && revision.part_article ? (
        <Link to={`/orders?diagnostic_part=${revision.part}`}>{revision.part_article}</Link>
      ) : null,
    ],
    ["Тип проверки", revision.check_type],
    ["Условия и режим", revision.conditions],
    ["Источник", revision.reference],
    [
      "Шаблон диагностики",
      revision.template_name && `${revision.template_name} · версия ${revision.template_version}`,
    ],
    ["Причина изменения", revision.reason],
  ];
  return (
    <>
      <Typography.Paragraph style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
        {revision.text}
      </Typography.Paragraph>
      <Descriptions
        column={{ xs: 1, sm: 2 }}
        size="small"
        items={fields
          .filter(([, value]) => value)
          .map(([label, children]) => ({ key: label, label, children }))}
      />
      {revision.measurements.length > 0 && (
        <ul>
          {revision.measurements.map((row, index) => (
            <li key={index}>
              {row.name} ·{" "}
              {row.actual === null || row.actual === undefined
                ? "Не измерено"
                : [row.actual, row.unit].filter(Boolean).join(" ")}
              {row.expected ? ` · Ожидалось ${row.expected}` : ""}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

function EntryCard({ revision, actions }: { revision: Diagnostic; actions?: React.ReactNode }) {
  return (
    <Card size="small" title={ENTRY_KINDS[revision.kind]} extra={actions}>
      <Space wrap style={{ marginBottom: 8 }}>
        <Tag
          color={
            revision.result === "fail"
              ? "error"
              : revision.result === "pass"
                ? "success"
                : undefined
          }
        >
          {RESULTS[revision.result]}
        </Tag>
        <Typography.Text type="secondary">
          {revision.author_name} · {dayjs(revision.created_at).format("DD.MM.YYYY HH:mm")} · Версия{" "}
          {revision.version}
        </Typography.Text>
      </Space>
      <RevisionDetails revision={revision} />
    </Card>
  );
}

function Versions({
  order,
  entry,
  close,
  showFiles,
}: {
  order: number;
  entry: Diagnostic;
  close: () => void;
  showFiles: (revision: Diagnostic) => void;
}) {
  const [page, setPage] = useState(1);
  const versions = useDiagnosticVersions(order, entry.entry_id, page);
  return (
    <Modal title="Версии записи" open width={760} footer={null} onCancel={close}>
      <Space direction="vertical" style={{ width: "100%" }}>
        {versions.error && <Alert type="error" message={getApiErrorDetail(versions.error)} />}
        {versions.isFetching && <Typography.Text>Загрузка…</Typography.Text>}
        {versions.data?.results.map((revision) => (
          <EntryCard
            key={revision.id}
            revision={revision}
            actions={
              <Button type="link" onClick={() => showFiles(revision)}>
                Файлы версии
              </Button>
            }
          />
        ))}
        <Pagination
          current={page}
          total={versions.data?.count}
          pageSize={25}
          onChange={setPage}
          showSizeChanger={false}
          hideOnSinglePage
        />
      </Space>
    </Modal>
  );
}

export function JournalPanel({
  order,
  canWrite,
  canAddendum,
}: {
  order: number;
  canWrite: boolean;
  canAddendum: boolean;
}) {
  const [page, setPage] = useState(1);
  const [editor, setEditor] = useState<Diagnostic | "new" | "addendum">();
  const [versions, setVersions] = useState<Diagnostic>();
  const [files, setFiles] = useState<Diagnostic>();
  const [publishTemplate, setPublishTemplate] = useState(false);
  const { role } = useAuth();
  const journal = useTechnicalList(order, "diagnostics", page);
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {canWrite && (
        <Space wrap>
          <Button type="primary" onClick={() => setEditor("new")}>
            Добавить запись
          </Button>
          {role === "admin" && (
            <Button onClick={() => setPublishTemplate(true)}>Шаблон диагностики</Button>
          )}
        </Space>
      )}
      {canAddendum && (
        <Button onClick={() => setEditor("addendum")}>Дополнить закрытый заказ</Button>
      )}
      {canWrite && <DiagnosticCapture order={order} />}
      {journal.error && <Alert type="error" message={getApiErrorDetail(journal.error)} />}
      {journal.isFetching && <Typography.Text>Загрузка…</Typography.Text>}
      {journal.data?.count === 0 && (
        <Typography.Text type="secondary">Записей диагностики пока нет</Typography.Text>
      )}
      {journal.data?.results.map((revision) => (
        <EntryCard
          key={revision.entry_id}
          revision={revision}
          actions={
            <Space wrap>
              <Button type="link" onClick={() => setFiles(revision)}>
                Файлы записи
              </Button>
              <Button type="link" onClick={() => setVersions(revision)}>
                Версии
              </Button>
              {canWrite && (
                <Button type="link" onClick={() => setEditor(revision)}>
                  Исправить
                </Button>
              )}
            </Space>
          }
        />
      ))}
      <Pagination
        current={page}
        total={journal.data?.count}
        pageSize={25}
        onChange={setPage}
        showSizeChanger={false}
        hideOnSinglePage
      />
      {editor && (
        <JournalEditor
          order={order}
          close={() => setEditor(undefined)}
          entry={typeof editor === "object" ? editor : undefined}
          addendum={editor === "addendum"}
        />
      )}
      {publishTemplate && (
        <DiagnosticTemplateForm order={order} close={() => setPublishTemplate(false)} />
      )}
      {versions && (
        <Versions
          order={order}
          entry={versions}
          close={() => setVersions(undefined)}
          showFiles={(revision) => {
            setVersions(undefined);
            setFiles(revision);
          }}
        />
      )}
      {files && (
        <Modal
          title={`Файлы записи №${files.entry_id}, версия ${files.version}`}
          width={840}
          open
          footer={null}
          onCancel={() => setFiles(undefined)}
        >
          <AttachmentPanel order={order} editable={canWrite} revision={files.id} />
        </Modal>
      )}
    </Space>
  );
}

function DiagnosticCapture({ order }: { order: number }) {
  const client = useQueryClient();
  return (
    <CaptureBar
      items={[]}
      onAdd={(media) => {
        const data = new FormData();
        data.set("file", media.file);
        data.set("kind", "diagnostic");
        if (media.source) data.set("source", media.source);
        void uploadOrderAttachment(order, data)
          .then(() => client.invalidateQueries({ queryKey: keys.diagnostics.order(order) }))
          .catch((error: unknown) =>
            notification.error({
              message: getApiErrorDetail(error, "Не удалось сохранить файл"),
            }),
          );
      }}
    />
  );
}
