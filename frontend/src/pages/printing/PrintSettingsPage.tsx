import { LabelOptions, type Options } from "@/pages/printing/LabelOptions";
import {
  ExperimentOutlined,
  PrinterOutlined,
  ReloadOutlined,
  ScanOutlined,
} from "@ant-design/icons";
import { Alert, Button, Card, Space, Spin, Typography } from "antd";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  type PrinterCommand,
  usePrinterCommand,
  usePrinterSettings,
  useSavePrinter,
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
  const save = useSavePrinter();
  const command = usePrinterCommand();
  if (role !== "admin")
    return <Alert type="warning" message="Настройки печати доступны только администратору" />;
  const data = settings.data;
  const busy = command.isPending || save.isPending || settings.isFetching;
  const disabled = busy || !!draft || !data?.device || settings.isError;
  const result = command.data;
  const refresh = () => {
    setDraft(undefined);
    command.reset();
    save.reset();
    void settings.refetch();
  };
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
      {data && (
        <Card
          size="small"
          title="Принтер этикеток"
          extra={
            <Button
              type="link"
              size="small"
              icon={<ReloadOutlined />}
              onClick={refresh}
              disabled={busy}
            >
              Обновить
            </Button>
          }
        >
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Typography.Text>
              Устройство — <strong>{data.device || "не настроено"}</strong>
            </Typography.Text>
            <Typography.Text type="secondary">
              Путь к принтеру TSPL задаётся на сервере в LABEL_PRINTER_DEVICE. Параметры печати
              общие для всех пользователей.
            </Typography.Text>
            <LabelOptions
              disabled={busy}
              value={draft ?? data.options}
              onChange={(v) => {
                setDraft(v);
                command.reset();
                save.reset();
              }}
            />
            {save.isError && (
              <Alert
                type="error"
                message={getApiErrorDetail(save.error, "Не удалось сохранить параметры")}
              />
            )}
            <Button
              type="primary"
              loading={save.isPending}
              disabled={!draft || busy}
              onClick={() =>
                draft &&
                save.mutate(draft, {
                  onSuccess: () => {
                    setDraft(undefined);
                    notification.success({ message: "Параметры печати сохранены" });
                  },
                })
              }
            >
              Сохранить параметры
            </Button>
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
