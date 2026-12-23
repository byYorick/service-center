import { guessMapping, label } from "./importFields";
import {
  Checkbox,
  Flex,
  Alert,
  Button,
  Modal,
  Select,
  Space,
  Table,
  Typography,
  Upload,
} from "antd";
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
  const [updates, setUpdates] = useState(false);
  const [reviewed, setReviewed] = useState(false);
  const report = action.data;
  const mapped = Object.values(mapping);
  const missing = report?.required_fields.filter((field) => !mapped.includes(field)) ?? [];
  const duplicates = mapped.filter((field, i) => mapped.indexOf(field) !== i);
  function invalidate() {
    setReady(undefined);
    setReviewed(false);
  }

  function reset() {
    invalidate();
    setUpdates(false);
    setApplied(false);
    setMapping({});
    action.reset();
  }

  return (
    <Modal
      title="Импорт документов и справочников"
      open
      width={880}
      closable={!action.isPending}
      maskClosable={!action.isPending}
      keyboard={!action.isPending}
      onCancel={close}
      footer={null}
    >
      <Flex vertical gap="middle">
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
        <Alert
          type={kind === "opening" ? "warning" : "info"}
          message={
            {
              opening: "При применении остатки сразу поступят на склад.",
              offer:
                "Сопоставление по поставщику и его артикулу. Пустые необязательные поля при обновлении сохранят прежние значения.",
              purchase: "Закупки будут созданы как черновики без движений склада и кассы.",
              alternative: "Аналоги добавляются как кандидаты и требуют проверки.",
            }[kind]
          }
          description={
            "До 500 строк, один лист Excel или CSV в UTF-8. Артикулы и даты введите текстом. Формат даты ГГГГ-ММ-ДД." +
            (kind === "offer"
              ? " Для проверки укажите также время, например 2026-01-15T10:00:00+03:00."
              : "")
          }
        />
        <Upload
          disabled={action.isPending}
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
                  setMapping(guessMapping(inspected.headers, inspected.fields)),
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
              scroll={{ x: 510 }}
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
                      options={report.fields.map((field) => ({
                        value: field,
                        label:
                          (report.required_fields.includes(field) ? "* " : "") +
                          label(field) +
                          " (" +
                          field +
                          ")",
                      }))}
                      onChange={(value?: string) => {
                        const next = { ...mapping };
                        if (value) next[header] = value;
                        else delete next[header];
                        invalidate();
                        setMapping(next);
                      }}
                    />
                  ),
                },
              ]}
            />
            <Typography.Text>Строк в таблице: {report.total}</Typography.Text>
            {missing.length > 0 && (
              <Alert
                type="warning"
                message={"Выберите обязательные поля — " + missing.map(label).join(", ")}
              />
            )}
            {duplicates.length > 0 && (
              <Alert
                type="error"
                message={"Повторное сопоставление — " + duplicates.map(label).join(", ")}
              />
            )}
            {kind === "offer" && (
              <Checkbox
                checked={updates}
                disabled={action.isPending}
                onChange={(event) => {
                  invalidate();
                  setUpdates(event.target.checked);
                }}
              >
                Разрешить обновление существующих предложений
              </Checkbox>
            )}
            {reviewed && !!report.preview?.length && (
              <Table
                size="small"
                rowKey="row"
                dataSource={report.preview}
                pagination={{ pageSize: 6 }}
                scroll={{ x: 650 }}
                columns={[
                  { title: "Строка", dataIndex: "row" },
                  { title: "Действие", dataIndex: "action" },
                  { title: "Деталь", render: (_, r) => r.sku + " · " + r.name },
                  { title: "Что будет записано", dataIndex: "details" },
                ]}
              />
            )}
            {reviewed && report.errors.length > 0 && (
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
                disabled={!file || !!missing.length || !!duplicates.length || !mapped.length}
                onClick={() => {
                  if (!file) return;
                  setReady(undefined);
                  action.mutate(
                    { file, config: { kind, mode: "preview", mapping, update_offers: updates } },
                    {
                      onSuccess: (preview) => {
                        setReviewed(true);
                        setReady(preview.token);
                      },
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
                    {
                      file,
                      config: {
                        kind,
                        mode: "apply",
                        mapping,
                        token: ready,
                        update_offers: updates,
                      },
                    },
                    {
                      onSuccess: () => {
                        setApplied(true);
                        invalidate();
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
      </Flex>
    </Modal>
  );
}
