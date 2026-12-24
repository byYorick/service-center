import { LabelOptions, type Options } from "@/pages/printing/LabelOptions";
import {
  ExperimentOutlined,
  PrinterOutlined,
  ReloadOutlined,
  ScanOutlined,
} from "@ant-design/icons";
import { Alert, Button, Card, Select, Space, Spin, Typography } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  type PrinterCommand,
  usePrinterCommand,
  usePrinterSettings,
  useSavePrinter,
  useTestDocument,
} from "@/api/hooks/usePrinting";
import { useAuth } from "@/auth/useAuth";
import { notification } from "@/shared/feedback";

const messages = {
  "test-label": "Тестовая этикетка отправлена. Проверьте рамку и штрихкод на ленте.",
  "self-test": "Команда самопроверки отправлена.",
  "gap-detect": "Команда калибровки отправлена.",
};

export function PrintSettingsPage() {
  const { role } = useAuth();
  const settings = usePrinterSettings(role === "admin");
  const [draft, setDraft] = useState<Options>();
  const save = useSavePrinter(false, draft);
  const saveDocument = useSavePrinter(true);
  const testDocument = useTestDocument();
  const [documentChoice, setDocumentChoice] = useState<string>();
  const command = usePrinterCommand();
  const [choice, setChoice] = useState<string>();
  if (role !== "admin") {
    return (
      <Alert type="warning" showIcon message="Настройки печати доступны только администратору" />
    );
  }

  const data = settings.data;
  const currentDocument = data?.document_queue ?? "";
  const allQueues = data?.printers ?? [];
  const queues = allQueues.filter((q) => q.name !== currentDocument);
  const documentQueues = allQueues.filter((q) => q.documents && q.name !== data?.queue);
  const selectedDocument = documentChoice ?? currentDocument;
  const documentPrinter = documentQueues.find((q) => q.name === selectedDocument);
  const documentChanged = selectedDocument !== currentDocument;
  const recommended = queues.filter((q) => q.recommended);
  const current = data?.queue ?? "";
  const suggested = !current && recommended.length === 1 ? recommended[0].name : "";
  const selected = choice ?? (current || suggested);
  const printer = queues.find((q) => q.name === selected);
  const missing = current && !queues.some((q) => q.name === current);
  const changed =
    selected !== current ||
    (!!draft &&
      (draft.mode !== data?.options.mode ||
        draft.speed !== data?.options.speed ||
        draft.density !== data?.options.density));
  const busy =
    saveDocument.isPending ||
    testDocument.isPending ||
    command.isPending ||
    save.isPending ||
    settings.isFetching;
  const disabled =
    busy || settings.isError || !data || (data.windows && (changed || !current || !!missing));
  const result = command.data;
  const resetDocument = () => {
    saveDocument.reset();
    testDocument.reset();
    setDocumentChoice(undefined);
  };
  const persistDocument = (queue: string) =>
    saveDocument.mutate(queue, {
      onSuccess: () => {
        resetDocument();
        notification.success({
          message: queue ? "Основной принтер сохранён" : "Прямая печать документов отключена",
        });
      },
    });
  const refresh = () => {
    resetDocument();
    setChoice(undefined);
    setDraft(undefined);
    command.reset();
    save.reset();
    void settings.refetch();
  };
  const persist = (queue: string) =>
    save.mutate(queue, {
      onSuccess: () => {
        setChoice(undefined);
        setDraft(undefined);
        command.reset();
        notification.success({ message: queue ? "Принтер сохранён" : "Печать отключена" });
      },
    });
  const run = (action: PrinterCommand) => command.mutate(action);
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%", maxWidth: 760 }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Настройки печати
      </Typography.Title>
      {settings.isLoading && <Spin />}
      {settings.isError && (
        <Alert
          type="error"
          showIcon
          message={getApiErrorDetail(settings.error, "Не удалось загрузить настройки печати")}
          action={<Button onClick={refresh}>Повторить</Button>}
        />
      )}
      {data?.windows && (
        <Card
          size="small"
          title="Документы"
          extra={
            <Button
              type="link"
              size="small"
              icon={<ReloadOutlined />}
              loading={settings.isFetching}
              disabled={busy}
              onClick={refresh}
            >
              Обновить список
            </Button>
          }
        >
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Typography.Text style={{ overflowWrap: "anywhere" }}>
              Основной принтер — <strong>{currentDocument || "не выбран"}</strong>
            </Typography.Text>
            {data.detail ? (
              <Alert type="error" showIcon message={data.detail} />
            ) : (
              <>
                {currentDocument && !documentQueues.some((q) => q.name === currentDocument) && (
                  <Alert
                    type="warning"
                    showIcon
                    message="Основной принтер недоступен. Проверьте подключение или выберите другой."
                  />
                )}
                <Select
                  aria-label="Основной принтер"
                  style={{ width: "100%" }}
                  showSearch
                  optionFilterProp="label"
                  placeholder="Выберите принтер для документов"
                  value={documentPrinter?.name}
                  disabled={busy || !documentQueues.length}
                  onChange={(name) => {
                    resetDocument();
                    setDocumentChoice(name);
                  }}
                  options={documentQueues.map((q) => ({
                    value: q.name,
                    label: [q.name, q.port].filter(Boolean).join(" · "),
                  }))}
                />
                {!documentQueues.length && (
                  <Alert
                    type="info"
                    showIcon
                    message="Добавьте принтер для документов в Windows и обновите список. GP-1224T предназначен для этикеток."
                  />
                )}
                {documentPrinter && (
                  <Typography.Text type="secondary" style={{ overflowWrap: "anywhere" }}>
                    Драйвер — {documentPrinter.driver || "не указан"}. Порт —{" "}
                    {documentPrinter.port || "не указан"}.
                  </Typography.Text>
                )}
              </>
            )}
            <Typography.Text type="secondary">
              Для квитанций, актов и чеков рядом с PDF появится кнопка печати. Выбор действует
              только в Service Center на этом компьютере.
            </Typography.Text>
            <Space wrap>
              <Button
                type="primary"
                disabled={busy || !documentChanged || !documentPrinter}
                loading={saveDocument.isPending && !!saveDocument.variables}
                onClick={() => persistDocument(selectedDocument)}
              >
                Сохранить основной принтер
              </Button>
              <Button
                icon={<PrinterOutlined />}
                disabled={busy || documentChanged || !currentDocument || !documentPrinter}
                loading={testDocument.isPending}
                onClick={() => testDocument.mutate(currentDocument)}
              >
                Пробная страница
              </Button>
              {currentDocument && (
                <Button
                  disabled={busy}
                  loading={saveDocument.isPending && !saveDocument.variables}
                  onClick={() => persistDocument("")}
                >
                  Только PDF
                </Button>
              )}
            </Space>
            {(saveDocument.isError || testDocument.isError) && (
              <Alert
                showIcon
                type="error"
                message={getApiErrorDetail(saveDocument.error || testDocument.error)}
              />
            )}
            {testDocument.data && (
              <Alert
                showIcon
                type={testDocument.data.ok ? "success" : "warning"}
                message={
                  testDocument.data.ok
                    ? `Пробная страница отправлена в «${testDocument.data.device}».`
                    : testDocument.data.detail
                }
              />
            )}
          </Space>
        </Card>
      )}
      {data?.windows && (
        <Card size="small" title="Принтер этикеток">
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Typography.Text style={{ overflowWrap: "anywhere" }}>
              Сохранённый принтер — <strong>{current || "не выбран"}</strong>
            </Typography.Text>
            {data.detail ? (
              <Alert showIcon type="error" message={data.detail} />
            ) : (
              <>
                {missing && (
                  <Alert
                    showIcon
                    type="warning"
                    message="Сохранённый принтер отсутствует в Windows. Проверьте подключение и обновите список."
                  />
                )}
                <Select
                  aria-label="Принтер этикеток"
                  style={{ width: "100%" }}
                  placeholder="Выберите принтер этикеток"
                  showSearch
                  optionFilterProp="label"
                  value={printer?.name}
                  disabled={busy || !queues.length}
                  options={queues.map((q) => ({
                    value: q.name,
                    label: [
                      q.name,
                      q.port,
                      q.recommended && !/1224[ -]*t/i.test(q.name) ? "GP-1224T" : "",
                    ]
                      .filter(Boolean)
                      .join(" · "),
                  }))}
                  onChange={(name) => {
                    setChoice(name);
                    command.reset();
                    save.reset();
                  }}
                />
                {printer && (
                  <Typography.Text type="secondary" style={{ overflowWrap: "anywhere" }}>
                    Драйвер — {printer.driver || "не указан"}. Порт — {printer.port || "не указан"}.
                  </Typography.Text>
                )}
                {printer && !printer.recommended ? (
                  <Alert
                    type="warning"
                    showIcon
                    message="Модель GP-1224T не распознана. Выбирайте только принтеры этикеток с поддержкой TSPL."
                  />
                ) : !current && !choice && suggested ? (
                  <Alert
                    type="info"
                    showIcon
                    message="Найден GP-1224T. Сохраните выбор, чтобы включить печать."
                  />
                ) : !current && recommended.length > 1 && !choice ? (
                  <Alert
                    type="info"
                    showIcon
                    message="Найдено несколько GP-1224T. Выберите нужный принтер по имени и порту."
                  />
                ) : null}
                {!recommended.length && (
                  <Typography.Text>
                    {queues.length ? "GP-1224T не найден." : "Windows не нашла принтеров."}{" "}
                    Проверьте подключение, установите{" "}
                    <Typography.Link
                      href="https://www.bartendersoftware.com/resources/printer-drivers/gprinter/gprinter-gp-1224t"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      драйвер GP-1224T
                    </Typography.Link>{" "}
                    и обновите список.
                  </Typography.Text>
                )}
              </>
            )}
            {printer && !data.detail && (
              <LabelOptions
                value={draft ?? data.options}
                disabled={busy}
                onChange={(value) => {
                  setDraft(value);
                  command.reset();
                  save.reset();
                }}
              />
            )}
            {save.isError && (
              <Alert
                type="error"
                showIcon
                message={getApiErrorDetail(save.error, "Не удалось сохранить принтер")}
              />
            )}
            <Space wrap>
              <Button
                type="primary"
                disabled={busy || !printer || !changed}
                loading={save.isPending && !!save.variables}
                onClick={() => persist(selected)}
              >
                Сохранить принтер
              </Button>
              {current && (
                <Button
                  disabled={busy}
                  loading={save.isPending && !save.variables}
                  onClick={() => persist("")}
                >
                  Отключить печать этикеток
                </Button>
              )}
            </Space>
          </Space>
        </Card>
      )}
      {data && (
        <Card size="small" title="Проверка этикеток">
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Typography.Text>
              Для проверки заправьте этикетки 30 × 20 мм с зазором 2 мм. После смены рулона
              выполните калибровку зазора.
            </Typography.Text>
            {!data.windows && (
              <Typography.Text type="secondary">
                На сервере Linux устройство задаётся в LABEL_PRINTER_DEVICE.
              </Typography.Text>
            )}
            <Space wrap>
              <Button
                icon={<PrinterOutlined />}
                type="primary"
                disabled={disabled}
                loading={command.isPending && command.variables === "test-label"}
                onClick={() => run("test-label")}
              >
                Печать тестовой этикетки
              </Button>
              <Button
                icon={<ExperimentOutlined />}
                disabled={disabled}
                loading={command.isPending && command.variables === "self-test"}
                onClick={() => run("self-test")}
              >
                Самопроверка
              </Button>
              <Button
                icon={<ScanOutlined />}
                disabled={disabled}
                loading={command.isPending && command.variables === "gap-detect"}
                onClick={() => run("gap-detect")}
              >
                Калибровка зазора
              </Button>
            </Space>
            {command.isError && (
              <Alert
                showIcon
                type="error"
                message={getApiErrorDetail(
                  command.error,
                  "Не удалось передать команду. Проверьте очередь печати.",
                )}
              />
            )}
            {result && (
              <Alert
                showIcon
                type={result.ok ? "success" : "warning"}
                message={
                  result.ok ? messages[command.variables] : result.detail || "Проверьте принтер"
                }
                description={<span style={{ overflowWrap: "anywhere" }}>{result.device}</span>}
              />
            )}
          </Space>
        </Card>
      )}
    </Space>
  );
}
