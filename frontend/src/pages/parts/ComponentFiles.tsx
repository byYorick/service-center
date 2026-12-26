import { Table } from "@/components/AdaptiveTable";
import { Button, Modal, Space, Typography, Upload, Tag } from "antd";
import { useEffect, useState } from "react";
import type { components } from "@/api/generated/schema";
import {
  downloadCatalogFile,
  readCatalogFile,
  useUploadComponentFile,
} from "@/api/hooks/useComponents";
import { notification } from "@/shared/feedback";
import { getApiErrorDetail } from "@/api/errors";

type Attachment = components["schemas"]["ComponentDetail"]["attachments"][number];

export function ComponentFiles({
  part,
  files,
  editable,
  inactive,
}: {
  part: number;
  files: Attachment[];
  editable: boolean;
  inactive: boolean;
}) {
  const upload = useUploadComponentFile(part, inactive);
  const [history, setHistory] = useState(false);
  const [photo, setPhoto] = useState<{ name: string; blob: Blob }>();
  const [url, setUrl] = useState("");
  const [loading, setLoading] = useState<number>();
  useEffect(() => {
    if (!photo) return;
    const objectUrl = URL.createObjectURL(photo.blob);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [photo]);
  const latest = new Map<string, Attachment>();
  for (const file of files)
    if ((latest.get(file.filename)?.version ?? 0) < file.version) latest.set(file.filename, file);
  async function send(file: File) {
    try {
      await upload.mutateAsync(file);
      notification.success({ message: "Файл добавлен" });
    } catch (error) {
      notification.error({ message: getApiErrorDetail(error, "Не удалось загрузить файл") });
    }
  }
  async function open(item: Attachment, preview = false) {
    setLoading(item.id);
    const path = "/parts/" + part + "/attachments/" + item.id + "/download/";
    try {
      if (preview) setPhoto({ name: item.filename, blob: await readCatalogFile(path, inactive) });
      else await downloadCatalogFile(path, item.filename, inactive);
    } catch (e) {
      notification.error({ message: getApiErrorDetail(e, "Файл недоступен") });
    } finally {
      setLoading(undefined);
    }
  }
  return (
    <section>
      <Space wrap>
        <Typography.Title level={5} style={{ margin: 0 }}>
          Фото и документация
        </Typography.Title>
        {editable && (
          <Upload
            accept=".pdf,.png,.jpg,.jpeg"
            showUploadList={false}
            disabled={upload.isPending}
            beforeUpload={(file) => {
              const old = latest.get(file.name);
              if (old)
                Modal.confirm({
                  title: "Добавить новую версию?",
                  content: file.name + " · версия " + old.version + " останется в истории.",
                  okText: "Добавить версию",
                  cancelText: "Отмена",
                  onOk: () => send(file),
                });
              else void send(file);
              return false;
            }}
          >
            <Button loading={upload.isPending}>Загрузить файл</Button>
          </Upload>
        )}
        {files.length > latest.size && (
          <Button onClick={() => setHistory(!history)}>
            {history ? "Только последние" : "История версий"}
          </Button>
        )}
      </Space>
      <p className="catalog-muted">
        PDF, JPEG и PNG до 10 МиБ. Занято{" "}
        {(files.reduce((sum, f) => sum + f.size, 0) / 1048576).toFixed(2)} из 50 МиБ. Для новой
        версии выберите файл с тем же именем.
      </p>
      <Table
        size="small"
        rowKey="id"
        pagination={{ pageSize: 8, hideOnSinglePage: true }}
        locale={{ emptyText: "Файлы отсутствуют" }}
        dataSource={history ? files : Array.from(latest.values())}
        columns={[
          {
            title: "Файл",
            render: (_, f) => (
              <div style={{ overflowWrap: "anywhere" }}>
                {f.filename}
                <div className="catalog-muted">
                  {new Date(f.created_at).toLocaleString("ru-RU")} · {Math.ceil(f.size / 1024)} КиБ
                </div>
              </div>
            ),
          },
          {
            title: "Версия",
            render: (_, f) => (
              <Tag color={latest.get(f.filename)?.id === f.id ? "blue" : undefined}>
                № {f.version}
              </Tag>
            ),
          },
          {
            title: "",
            render: (_, f) => (
              <Space wrap>
                {f.mime_type.startsWith("image/") && (
                  <Button
                    size="small"
                    onClick={() => void open(f, true)}
                    loading={loading === f.id}
                  >
                    Фото
                  </Button>
                )}
                <Button type="link" onClick={() => void open(f)}>
                  Скачать
                </Button>
              </Space>
            ),
          },
        ]}
      />
      {photo && (
        <Modal
          open
          footer={null}
          width={760}
          title={photo.name}
          onCancel={() => {
            setPhoto(undefined);
            setUrl("");
          }}
        >
          {url && (
            <img
              src={url}
              alt={photo.name}
              style={{ width: "100%", maxHeight: "70vh", objectFit: "contain" }}
            />
          )}
        </Modal>
      )}
    </section>
  );
}
