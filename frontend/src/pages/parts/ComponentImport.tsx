import { Alert, Button, Checkbox, Modal, Select, Space, Table, Typography, Upload } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  downloadCatalogFile,
  useImportComponents,
  type ImportReport,
} from "@/api/hooks/useComponents";
import { notification } from "@/shared/feedback";

const FIELD_NAMES: Record<string, string> = {
  sku: "SKU",
  name: "Наименование",
  manufacturer: "Производитель",
  mpn: "MPN",
  package: "Корпус",
  markings: "Маркировки",
  category_id: "ID категории",
  unit: "Единица учёта",
  sale_price: "Цена продажи",
  min_stock: "Минимальный остаток",
  target_stock: "Целевой остаток",
  parameter_source: "Источник параметров",
  parameter_conditions: "Условия измерения",
  parameter_confidence: "Уверенность, %",
};

function canUpdate(field: string) {
  return field && field !== "sku" && !field.startsWith("parameter_");
}

export function ComponentImport({ onClose }: { onClose: () => void }) {
  const request = useImportComponents();
  const [file, setFile] = useState<File>();
  const [info, setInfo] = useState<ImportReport>();
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [updates, setUpdates] = useState<string[]>([]);
  const [report, setReport] = useState<ImportReport>();
  const [applied, setApplied] = useState(false);
  const [error, setError] = useState("");

  async function inspect(input: File) {
    setFile(input);
    setInfo(undefined);
    setReport(undefined);
    setApplied(false);
    setError("");
    try {
      const data = await request.mutateAsync({ file: input, config: { mode: "inspect" } });
      const fields = data.headers.filter((header) => data.available_fields.includes(header));
      setMapping(Object.fromEntries(fields.map((field) => [field, field])));
      setUpdates(fields.filter(canUpdate));
      setInfo(data);
    } catch (failure) {
      setError(getApiErrorDetail(failure, "Не удалось прочитать таблицу"));
    }
  }

  function changeMapping(header: string, next?: string) {
    const previous = mapping[header];
    const mapped = { ...mapping };
    delete mapped[header];
    if (next) mapped[header] = next;
    setMapping(mapped);
    setUpdates((fields) =>
      fields.filter((field) => field !== previous).concat(next && canUpdate(next) ? [next] : []),
    );
    setReport(undefined);
    setApplied(false);
    setError("");
  }

  async function submit(mode: "preview" | "apply") {
    if (!file) return;
    const token = mode === "apply" ? report?.token : undefined;
    setReport(undefined);
    setApplied(false);
    setError("");
    try {
      const result = await request.mutateAsync({
        file,
        config: { mode, mapping, update_fields: updates, token },
      });
      setReport(result);
      setApplied(mode === "apply" && result.errors.length === 0);
    } catch (failure) {
      setError(getApiErrorDetail(failure, "Не удалось выполнить импорт"));
    }
  }

  return (
    <Modal
      title="Импорт каталога"
      open
      width={760}
      onCancel={() => {
        if (!request.isPending) onClose();
      }}
      footer={
        <Space>
          <Button disabled={request.isPending} onClick={onClose}>
            Закрыть
          </Button>
          <Button
            disabled={!info || !Object.values(mapping).includes("sku")}
            loading={request.isPending}
            onClick={() => void submit("preview")}
          >
            Проверить без записи
          </Button>
          <Button
            type="primary"
            disabled={!report?.token || report.errors.length > 0 || applied}
            loading={request.isPending}
            onClick={() => void submit("apply")}
          >
            Применить импорт
          </Button>
        </Space>
      }
    >
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        <Space wrap>
          <Button
            onClick={() =>
              void downloadCatalogFile("/part-imports/template/", "component-catalog.xlsx").catch(
                () => notification.error({ message: "Не удалось скачать шаблон" }),
              )
            }
          >
            Скачать шаблон XLSX
          </Button>
          <Upload
            accept=".xlsx,.csv"
            disabled={request.isPending}
            showUploadList={false}
            beforeUpload={(input) => {
              void inspect(input);
              return false;
            }}
          >
            <Button disabled={request.isPending}>Выбрать XLSX или CSV</Button>
          </Upload>
          {file && <Typography.Text>{file.name}</Typography.Text>}
        </Space>
        <Typography.Text type="secondary">
          До 5000 строк и 5 МиБ. Для существующих SKU изменяются только отмеченные поля. Пустые
          ячейки пропускаются.
        </Typography.Text>
        {error && <Alert type="error" message={error} />}
        {info && (
          <Table
            size="small"
            rowKey={(header) => header}
            dataSource={info.headers}
            pagination={false}
            scroll={{ y: 340 }}
            columns={[
              { title: "Колонка файла", render: (_, header) => header },
              {
                title: "Поле каталога",
                render: (_, header) => (
                  <Select
                    aria-label={`Поле для ${header}`}
                    showSearch
                    optionFilterProp="label"
                    allowClear
                    disabled={request.isPending}
                    value={mapping[header]}
                    placeholder="Пропустить"
                    onChange={(next?: string) => changeMapping(header, next)}
                    style={{ width: "100%", minWidth: 170 }}
                    options={info.available_fields
                      .filter(
                        (field) =>
                          mapping[header] === field || !Object.values(mapping).includes(field),
                      )
                      .map((field) => ({
                        value: field,
                        label: FIELD_NAMES[field] ? `${FIELD_NAMES[field]} (${field})` : field,
                      }))}
                  />
                ),
              },
              {
                title: "Обновлять существующие",
                render: (_, header) => {
                  const field = mapping[header];
                  return canUpdate(field) ? (
                    <Checkbox
                      aria-label={`Обновлять ${field}`}
                      disabled={request.isPending}
                      checked={updates.includes(field)}
                      onChange={(event) => {
                        setUpdates((fields) =>
                          event.target.checked
                            ? [...fields, field]
                            : fields.filter((item) => item !== field),
                        );
                        setReport(undefined);
                        setApplied(false);
                      }}
                    />
                  ) : null;
                },
              },
            ]}
          />
        )}
        {report && (
          <Alert
            type={report.errors.length ? "error" : "success"}
            message={applied ? "Импорт применён" : "Предварительный просмотр"}
            description={`Строк: ${report.total}. Новые: ${report.created}. Обновления: ${report.updated}. Без изменений: ${report.unchanged}. Ошибки: ${report.errors.length}.`}
          />
        )}
        {Boolean(report?.errors.length) && (
          <Table
            rowKey="row"
            size="small"
            dataSource={report?.errors}
            pagination={{ pageSize: 10 }}
            columns={[
              { title: "Строка", dataIndex: "row" },
              { title: "SKU", dataIndex: "sku" },
              { title: "Поле", dataIndex: "field" },
              { title: "Ошибка", dataIndex: "message" },
            ]}
          />
        )}
      </Space>
    </Modal>
  );
}
