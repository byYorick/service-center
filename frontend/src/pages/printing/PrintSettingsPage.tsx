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
        Gprinter GP-1224T, этикетка 30×20 мм. Путь устройства задаётся на сервере
        (`LABEL_PRINTER_DEVICE`). После смены рулона выполните калибровку зазора.
      </Typography.Paragraph>

      <Descriptions bordered size="small" column={1} style={{ maxWidth: 560 }}>
        <Descriptions.Item label="Устройство">
          {device || "Задаётся на сервере (LABEL_PRINTER_DEVICE)"}
        </Descriptions.Item>
        <Descriptions.Item label="Последний ответ">{lastDetail || "—"}</Descriptions.Item>
      </Descriptions>

      <Space wrap>
        <Button
          icon={<ExperimentOutlined />}
          loading={selfTest.isPending}
          onClick={async () => {
            try {
              const result = await selfTest.mutateAsync();
              if (result.device) {
                setDevice(result.device);
              }
              setLastDetail(result.detail || (result.ok ? "ok" : "ошибка"));
              notifyAction(result, "Self-test выполнен", "Self-test не удался");
            } catch (error) {
              notification.error({
                message: getApiErrorDetail(error, "Не удалось выполнить self-test"),
              });
            }
          }}
        >
          Self-test
        </Button>
        <Button
          icon={<ScanOutlined />}
          loading={gapDetect.isPending}
          onClick={async () => {
            try {
              const result = await gapDetect.mutateAsync();
              if (result.device) {
                setDevice(result.device);
              }
              setLastDetail(result.detail || (result.ok ? "ok" : "ошибка"));
              notifyAction(result, "Калибровка зазора выполнена", "Калибровка зазора не удалась");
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
