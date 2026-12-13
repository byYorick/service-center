import {
  Alert,
  Button,
  Card,
  Checkbox,
  Descriptions,
  Form,
  Input,
  Modal,
  Pagination,
  Popconfirm,
  Select,
  Space,
  Tag,
  Upload,
} from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  downloadCaseFile,
  useCaseEditor,
  useCaseHistory,
  type CaseDraft,
  type CaseFileWrite,
  type CaseRevision,
} from "@/api/hooks/useKnowledge";
import type { RepairCase } from "@/api/hooks/useQuality";
import { notification } from "@/shared/feedback";

const states = {
  draft: "Черновик",
  review: "На проверке",
  published: "Опубликован",
  retired: "Снят с публикации",
};
const content = [
  ["symptom", "Симптом", 500],
  ["cause", "Причина", 1000],
  ["action", "Решение", 1500],
  ["outcome", "Результат", 500],
] as const;

function DraftFields({ entry, save }: { entry: RepairCase; save: (data: CaseDraft) => void }) {
  return (
    <Form layout="vertical" initialValues={entry} onFinish={save}>
      {content.map(([key, title, maxLength]) => (
        <Form.Item
          key={key}
          label={title}
          name={key}
          rules={[{ required: true, whitespace: true }]}
        >
          <Input.TextArea rows={2} maxLength={maxLength} />
        </Form.Item>
      ))}
      <Form.Item label="Теги" name="tags">
        <Select mode="tags" maxCount={12} />
      </Form.Item>
      <Form.Item
        label="Источник изменений"
        name="source"
        rules={[{ required: true, whitespace: true }]}
      >
        <Input maxLength={255} />
      </Form.Item>
      <Button htmlType="submit" type="primary">
        Создать черновик
      </Button>
    </Form>
  );
}

function CaseFileForm({ save }: { save: (data: CaseFileWrite) => void }) {
  const [file, setFile] = useState<File>();
  return (
    <Form<Omit<CaseFileWrite, "file">>
      layout="vertical"
      initialValues={{ kind: "schematic" }}
      onFinish={(fields) => file && save({ ...fields, file })}
    >
      <Form.Item name="kind" label="Тип файла">
        <Select
          options={[
            { value: "schematic", label: "Схема" },
            { value: "firmware", label: "Прошивка" },
          ]}
        />
      </Form.Item>
      <Form.Item
        name="source"
        label="Источник файла"
        rules={[{ required: true, whitespace: true }]}
      >
        <Input maxLength={255} />
      </Form.Item>
      <Form.Item
        name="compatibility"
        label="Применимость"
        rules={[{ required: true, whitespace: true }]}
      >
        <Input maxLength={255} />
      </Form.Item>
      <Form.Item noStyle shouldUpdate={(previous, current) => previous.kind !== current.kind}>
        {({ getFieldValue }) =>
          getFieldValue("kind") === "firmware" && (
            <Form.Item
              name="expected_sha256"
              label="SHA-256 из документации"
              rules={[{ required: true }]}
            >
              <Input maxLength={64} />
            </Form.Item>
          )
        }
      </Form.Item>
      <Form.Item name="rights_confirmed" valuePropName="checked">
        <Checkbox>Подтверждаю право хранить и использовать файл</Checkbox>
      </Form.Item>
      <Space wrap>
        <Upload
          accept=".pdf,.jpg,.jpeg,.png,.bin"
          maxCount={1}
          beforeUpload={(next) => {
            setFile(next);
            return false;
          }}
          onRemove={() => {
            setFile(undefined);
          }}
        >
          <Button>Выбрать файл</Button>
        </Upload>
        <Button htmlType="submit" type="primary" disabled={!file}>
          Приложить файл
        </Button>
      </Space>
    </Form>
  );
}

export function CaseHistory({
  entry,
  admin,
  close,
}: {
  entry: RepairCase;
  admin: boolean;
  close: () => void;
}) {
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState(false);
  const [attachment, setAttachment] = useState<number>();
  const history = useCaseHistory(entry.id, page);
  const editor = useCaseEditor(entry.id);
  const error = history.error || editor.create.error || editor.action.error || editor.upload.error;
  const change = (row: CaseRevision, operation: "review" | "publish" | "retire") =>
    editor.action.mutate({
      revision: row.id,
      operation,
      confirmed_anonymized: operation === "publish",
    });

  return (
    <Modal title="Версии случая ремонта" open onCancel={close} footer={null} width={760}>
      <Space direction="vertical" size="middle">
        {error && <Alert type="error" message={getApiErrorDetail(error)} />}
        {admin && (
          <Button onClick={() => setDraft(!draft)}>
            {draft ? "Закрыть черновик" : "Создать версию"}
          </Button>
        )}
        {draft && (
          <DraftFields
            entry={entry}
            save={(data) =>
              editor.create.mutate(data, {
                onSuccess: () => {
                  setDraft(false);
                  setPage(1);
                },
              })
            }
          />
        )}
        {history.data?.results.map((row) => (
          <Card
            key={row.id}
            size="small"
            title={
              <Space>
                Версия {row.version}
                <Tag>{states[row.state]}</Tag>
              </Space>
            }
          >
            <Descriptions size="small" column={1}>
              {content.map(([key, title]) => (
                <Descriptions.Item key={key} label={title}>
                  {row[key]}
                </Descriptions.Item>
              ))}
              <Descriptions.Item label="Источник">{row.source}</Descriptions.Item>
              <Descriptions.Item label="Теги">{row.tags.join(", ") || "—"}</Descriptions.Item>
            </Descriptions>
            {row.files.map((file) => (
              <Descriptions key={file.id} size="small" column={1} title={file.filename}>
                <Descriptions.Item label="Источник и применимость">
                  {file.source} · {file.compatibility}
                </Descriptions.Item>
                <Descriptions.Item label="SHA-256">
                  <TypographyCode value={file.sha256} />
                </Descriptions.Item>
                <Descriptions.Item>
                  <Button
                    type="link"
                    onClick={() =>
                      void downloadCaseFile(entry.id, row.id, file).catch((downloadError) =>
                        notification.error({ message: getApiErrorDetail(downloadError) }),
                      )
                    }
                  >
                    Скачать
                  </Button>
                </Descriptions.Item>
              </Descriptions>
            ))}
            {admin && (
              <Space wrap>
                {row.state === "draft" && (
                  <>
                    <Button onClick={() => setAttachment(row.id)}>
                      Добавить схему или прошивку
                    </Button>
                    <Button onClick={() => change(row, "review")} loading={editor.action.isPending}>
                      Передать на проверку
                    </Button>
                  </>
                )}
                {row.state === "review" && (
                  <Popconfirm
                    title="Текст и файлы проверены на персональные данные?"
                    onConfirm={() => change(row, "publish")}
                    okText="Опубликовать"
                    cancelText="Отмена"
                  >
                    <Button loading={editor.action.isPending}>Опубликовать</Button>
                  </Popconfirm>
                )}
                {row.state === "published" && row.version === entry.version && (
                  <Popconfirm
                    title="Снять случай с публикации?"
                    onConfirm={() => change(row, "retire")}
                    okText="Снять"
                    cancelText="Отмена"
                  >
                    <Button>Снять с публикации</Button>
                  </Popconfirm>
                )}
              </Space>
            )}
            {attachment === row.id && row.state === "draft" && (
              <CaseFileForm
                save={(data) =>
                  editor.upload.mutate(
                    { ...data, revision: row.id },
                    { onSuccess: () => setAttachment(undefined) },
                  )
                }
              />
            )}
          </Card>
        ))}
        <Pagination
          current={page}
          total={history.data?.count}
          pageSize={25}
          onChange={setPage}
          hideOnSinglePage
        />
      </Space>
    </Modal>
  );
}

function TypographyCode({ value }: { value: string }) {
  return <code>{value}</code>;
}
