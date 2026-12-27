import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Form, Modal, Select, Space } from "antd";
import { useEffect, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  readOrderAttachment,
  useTechnicalList,
  useWriteTechnical,
  type OrderAttachment,
} from "@/api/hooks/useDiagnostics";
import { notification } from "@/shared/feedback";
import { CaptureBar } from "@/components/MediaCapture/CaptureBar";
import { uploadOrderAttachment } from "@/api/hooks/useDiagnostics";
import { useQueryClient } from "@tanstack/react-query";
import { keys } from "@/api/keys";
import { useAuth } from "@/auth/useAuth";
import { ATTACHMENT_KINDS, ENTRY_KINDS } from "./labels";

export function AttachmentPanel({
  order,
  editable,
  revision,
  captureKind,
}: {
  order: number;
  editable: boolean;
  revision?: number;
  captureKind?: OrderAttachment["kind"];
}) {
  const [page, setPage] = useState(1);
  const [upload, setUpload] = useState(false);
  const [preview, setPreview] = useState<{ url: string; name: string; video: boolean }>();
  const attachments = useTechnicalList(order, "attachments", page, revision);
  const queryClient = useQueryClient();
  const { role } = useAuth();
  const workshop = role === "admin" || role === "technician";
  const allowedCapture =
    captureKind === "repair" || captureKind === "quality" || captureKind === "diagnostic"
      ? workshop
        ? captureKind
        : undefined
      : captureKind;
  useEffect(
    () => () => {
      if (preview) URL.revokeObjectURL(preview.url);
    },
    [preview],
  );

  async function open(file: OrderAttachment, asPreview = false) {
    try {
      const blob = await readOrderAttachment(order, file.id);
      if (asPreview && !blob.type.startsWith("image/") && !blob.type.startsWith("video/"))
        throw new Error("Формат просмотра недоступен");
      const url = URL.createObjectURL(blob);
      if (asPreview)
        setPreview({ url, name: file.filename, video: blob.type.startsWith("video/") });
      else {
        const link = document.createElement("a");
        link.href = url;
        link.download = file.filename;
        link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось открыть файл") });
    }
  }
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {editable && (
        <Space wrap>
          <Button type="primary" onClick={() => setUpload(true)}>
            Прикрепить файл
          </Button>
        </Space>
      )}
      {editable && allowedCapture && (
        <CaptureBar
          items={[]}
          onAdd={(media) => {
            const data = new FormData();
            data.set("file", media.file);
            data.set("kind", allowedCapture);
            if (media.source) data.set("source", media.source);
            if (revision && allowedCapture === "diagnostic") data.set("revision", String(revision));
            void uploadOrderAttachment(order, data)
              .then(() => {
                setPage(1);
                return queryClient.invalidateQueries({ queryKey: keys.diagnostics.order(order) });
              })
              .catch((error: unknown) =>
                notification.error({
                  message: getApiErrorDetail(error, "Не удалось сохранить файл"),
                }),
              );
          }}
        />
      )}
      {attachments.error && <Alert type="error" message={getApiErrorDetail(attachments.error)} />}
      <Table<OrderAttachment>
        rowKey="id"
        size="small"
        dataSource={attachments.data?.results}
        loading={attachments.isFetching}
        pagination={{
          current: page,
          total: attachments.data?.count,
          pageSize: 25,
          showSizeChanger: false,
          onChange: setPage,
        }}
        locale={{ emptyText: "Вложений пока нет" }}
        columns={[
          { title: "Файл", dataIndex: "filename" },
          { title: "Тип", render: (_, file) => ATTACHMENT_KINDS[file.kind] },
          { title: "Версия файла", dataIndex: "version" },
          {
            title: "Версия записи",
            render: (_, file) => (file.revision_id == null ? "—" : `#${file.revision_id}`),
          },
          {
            title: "",
            render: (_, file) => (
              <Space wrap>
                {(file.mime_type.startsWith("image/") || file.mime_type.startsWith("video/")) && (
                  <Button type="link" onClick={() => void open(file, true)}>
                    Просмотр
                  </Button>
                )}
                <Button type="link" onClick={() => void open(file)}>
                  Скачать
                </Button>
              </Space>
            ),
          },
        ]}
      />
      {upload && (
        <UploadForm
          order={order}
          revision={revision}
          close={() => setUpload(false)}
          saved={() => setPage(1)}
        />
      )}
      <Modal
        title={preview?.name}
        open={Boolean(preview)}
        footer={null}
        onCancel={() => setPreview(undefined)}
        width={780}
      >
        {preview &&
          (preview.video ? (
            <video src={preview.url} controls style={{ width: "100%", maxHeight: "75vh" }} />
          ) : (
            <img
              src={preview.url}
              alt={preview.name}
              style={{ maxWidth: "100%", maxHeight: "75vh" }}
            />
          ))}
      </Modal>
    </Space>
  );
}

function UploadForm({
  order,
  close,
  saved,
  revision,
}: {
  order: number;
  close: () => void;
  saved: () => void;
  revision?: number;
}) {
  const [form] = Form.useForm<{ kind: OrderAttachment["kind"]; revision?: number }>();
  const [file, setFile] = useState<File>();
  const kind = Form.useWatch("kind", form);
  const recent = useTechnicalList(order, "diagnostics", 1);
  const save = useWriteTechnical(order);
  const { role } = useAuth();
  const kinds = Object.entries(ATTACHMENT_KINDS).filter(([value]) =>
    role === "receptionist" ? value === "intake" || value === "document" : true,
  );
  return (
    <Modal
      title="Прикрепить файл"
      open
      onCancel={() => {
        if (!save.isPending) close();
      }}
      onOk={() => form.submit()}
      okText="Загрузить"
      cancelText="Отмена"
      okButtonProps={{ disabled: !file }}
      confirmLoading={save.isPending}
    >
      <Form
        form={form}
        layout="vertical"
        initialValues={{ kind: revision ? "diagnostic" : "intake" }}
        onFinish={async (values) => {
          if (!file) return;
          const data = new FormData();
          data.set("file", file);
          data.set("kind", values.kind);
          const pickedRevision = revision ?? values.revision;
          if (values.kind === "diagnostic" && pickedRevision)
            data.set("revision", String(pickedRevision));
          try {
            await save.mutateAsync({ type: "attachment", data });
            saved();
            close();
          } catch (error) {
            notification.error({ message: getApiErrorDetail(error, "Не удалось загрузить файл") });
          }
        }}
      >
        <Form.Item name="kind" label="Тип вложения" rules={[{ required: true }]}>
          <Select
            disabled={Boolean(revision)}
            options={kinds.map(([value, label]) => ({ value, label }))}
          />
        </Form.Item>
        {kind === "diagnostic" && !revision && (
          <Form.Item name="revision" label="Версия записи диагностики">
            <Select
              allowClear
              options={recent.data?.results.map((row) => ({
                value: row.id,
                label: `${ENTRY_KINDS[row.kind]} №${row.entry_id}, версия ${row.version} · ${row.text.slice(0, 60)}`,
              }))}
            />
          </Form.Item>
        )}
        <Form.Item
          label="Файл"
          htmlFor="order-attachment-file"
          required
          extra={
            kind === "intake"
              ? "JPEG, PNG, WebM или MP4"
              : kind === "document"
                ? "JPEG, PNG или PDF, до 10 МиБ"
                : "JPEG, PNG, WebM или MP4"
          }
        >
          <input
            id="order-attachment-file"
            type="file"
            accept={
              kind === "intake"
                ? "image/jpeg,image/png,video/webm,video/mp4"
                : kind === "document"
                  ? "image/jpeg,image/png,application/pdf"
                  : "image/jpeg,image/png,video/webm,video/mp4,application/pdf"
            }
            onChange={(event) => setFile(event.currentTarget.files?.[0])}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
