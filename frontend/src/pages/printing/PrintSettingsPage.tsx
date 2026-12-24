import { Alert, Button, Descriptions, Space, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { ExperimentOutlined, ScanOutlined } from "@ant-design/icons";
import { useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { usePrinterGapDetect, usePrinterSelfTest } from "@/api/hooks/usePrinting";
import { useAuth } from "@/auth/useAuth";

function notifyAction(
  result: { ok: boolean; detail?: string },
  okMessage: string,
  failFallback: string,
): void {
  if (result.ok) {
    notification.success({ message: okMessage });
    return;
  }
  notification.warning({
    message: failFallback,
    description: result.detail || "Принтер недоступен или устройство не настроено",
  });
}

export function PrintSettingsPage() {
  const { role } = useAuth();
  const selfTest = usePrinterSelfTest();
  const gapDetect = usePrinterGapDetect();
  const [device, setDevice] = useState<string | null>(null);
  const [lastDetail, setLastDetail] = useState<string | null>(null);

  if (role !== "admin") {
    return (
      <Alert type="warning" showIcon message="Настройки печати доступны только администратору" />
    );
  }

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Настройки печати этикеток
      </Typography.Title>
      <Typography.Paragraph type="secondary" style={{ marginTop: 0 }}>
        Gprinter GP-1224T, этикетка 30×20 мм. В Windows задайте точное имя очереди в переменной
        SC_LABEL_PRINTER и перезапустите программу. На сервере Linux используйте
        LABEL_PRINTER_DEVICE. После смены рулона выполните калибровку зазора.
      </Typography.Paragraph>

      <Descriptions bordered size="small" column={1} style={{ maxWidth: 560 }}>
        <Descriptions.Item label="Устройство">
          {device || "Выполните самопроверку для определения устройства"}
        </Descriptions.Item>
        <Descriptions.Item label="Последний ответ">{lastDetail || "—"}</Descriptions.Item>
      </Descriptions>

      <Space wrap>
        <Button
          icon={<ExperimentOutlined />}
          disabled={gapDetect.isPending}
          loading={selfTest.isPending}
          onClick={async () => {
            try {
              const result = await selfTest.mutateAsync();
              if (result.device) {
                setDevice(result.device);
              }
              setLastDetail(result.detail || (result.ok ? "Команда отправлена" : "ошибка"));
              notifyAction(result, "Команда самопроверки отправлена", "Ошибка самопроверки");
            } catch (error) {
              notification.error({
                message: getApiErrorDetail(error, "Не удалось выполнить самопроверку"),
              });
            }
          }}
        >
          Самопроверка
        </Button>
        <Button
          icon={<ScanOutlined />}
          disabled={selfTest.isPending}
          loading={gapDetect.isPending}
          onClick={async () => {
            try {
              const result = await gapDetect.mutateAsync();
              if (result.device) {
                setDevice(result.device);
              }
              setLastDetail(result.detail || (result.ok ? "Команда отправлена" : "ошибка"));
              notifyAction(result, "Команда калибровки отправлена", "Калибровка зазора не удалась");
            } catch (error) {
              notification.error({
                message: getApiErrorDetail(error, "Не удалось выполнить gap-detect"),
              });
            }
          }}
        >
          Калибровка зазора
        </Button>
      </Space>
    </Space>
  );
}
