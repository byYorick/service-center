import { Alert, Button, Modal, Select, Space, Table, Typography, Upload } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  downloadImportTemplate,
  useDocumentImport,
  type DocumentImportKind,
} from "@/api/hooks/useDocumentImport";
import { notification } from "@/shared/feedback";

const LABELS = {
  opening: "Начальные остатки",
  purchase: "Черновики закупок",
  offer: "Предложения поставщиков",
  alternative: "Кандидаты в аналоги",
};

export function DocumentImportDialog({
  close,
  initialKind = "opening",
}: {
  close: () => void;
  initialKind?: DocumentImportKind;
}) {
  const [kind, setKind] = useState(initialKind);
  const [file, setFile] = useState<File>();
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [ready, setReady] = useState<string>();
  const [applied, setApplied] = useState(false);
  const action = useDocumentImport();
  const report = action.data;
  function reset() {
    setReady(undefined);
    setApplied(false);
    setMapping({});
    action.reset();
  }

  return (
    <Modal title="Импорт документов и справочников" open width={720} onCancel={close} footer={null}>
      <Space direction="vertical" size="middle">
        <Space wrap>
          <Select
            aria-label="Вид импорта"
            value={kind}
            disabled={action.isPending}
            options={Object.entries(LABELS).map(([value, label]) => ({ value, label }))}
            onChange={(value) => {
              setKind(value);
              setFile(undefined);
              reset();
            }}
          />
          <Button
            onClick={() =>
              void downloadImportTemplate(kind).catch((error: unknown) =>
                notification.error({ message: getApiErrorDetail(error) }),
              )
            }
          >
            Скачать шаблон
          </Button>
        </Space>
        <Upload
          accept=".csv,.xlsx"
          key={kind}
          showUploadList={false}
          beforeUpload={(next) => {
            reset();
            setFile(next);
            action.mutate(
              { file: next, config: { kind, mode: "inspect" } },
              {
                onSuccess: (inspected) =>
                  setMapping(
                    Object.fromEntries(
                      inspected.headers
                        .filter((header) => inspected.fields.includes(header))
                        .map((header) => [header, header]),
                    ),
                  ),
              },
            );
            return false;
          }}
        >
          <Button disabled={action.isPending}>Выбрать XLSX или CSV</Button>
        </Upload>
        {file && <Typography.Text>{file.name}</Typography.Text>}
        {action.error && <Alert type="error" message={getApiErrorDetail(action.error)} />}
        {report && !applied && (
          <>
            <Table
              size="small"
              rowKey="header"
              pagination={{ pageSize: 8 }}
              dataSource={report.headers.map((header) => ({ header }))}
              columns={[
                { title: "Заголовок в файле", dataIndex: "header" },
                {
                  title: "Поле",
                  render: (_, { header }) => (
                    <Select
                      aria-label={`Поле для ${header}`}
                      value={mapping[header]}
                      allowClear
                      disabled={action.isPending}
                      popupMatchSelectWidth={false}
                      placeholder="Пропустить"
                      options={report.fields.map((field) => ({ value: field, label: field }))}
                      onChange={(value?: string) => {
                        const next = { ...mapping };
                        if (value) next[header] = value;
                        else delete next[header];
                        setReady(undefined);
                        setMapping(next);
                      }}
                    />
                  ),
                },
              ]}
            />
            <Typography.Text>Строк в таблице: {report.total}</Typography.Text>
            {report.errors.length > 0 && (
              <Table
                rowKey="row"
                size="small"
                dataSource={report.errors}
                columns={[
                  { title: "Строка", dataIndex: "row" },
                  { title: "Ошибка", dataIndex: "message" },
                ]}
              />
            )}
            {ready && (
              <Alert
                type="success"
                message={
                  report.repeated
                    ? "Таблица уже применена. Повтор не создаст новые записи."
                    : "Проверка пройдена. Подтвердите применение."
                }
              />
            )}
            <Space wrap>
              <Button
                loading={action.isPending}
                disabled={!file || !Object.keys(mapping).length}
                onClick={() => {
                  if (!file) return;
                  setReady(undefined);
                  action.mutate(
                    { file, config: { kind, mode: "preview", mapping } },
                    {
                      onSuccess: (preview) => setReady(preview.token),
                    },
                  );
                }}
              >
                Проверить без записи
              </Button>
              <Button
                type="primary"
                loading={action.isPending}
                disabled={!file || !ready}
                onClick={() =>
                  file &&
                  ready &&
                  action.mutate(
                    { file, config: { kind, mode: "apply", mapping, token: ready } },
                    {
                      onSuccess: () => {
                        setApplied(true);
                        setReady(undefined);
                      },
                    },
                  )
                }
              >
                Применить импорт
              </Button>
            </Space>
          </>
        )}
        {applied && report && (
          <Alert
            type="success"
            message={
              report.repeated
                ? "Повтор подтверждён. Новых записей нет."
                : `Применено строк: ${report.applied}`
            }
          />
        )}
      </Space>
    </Modal>
  );
}
