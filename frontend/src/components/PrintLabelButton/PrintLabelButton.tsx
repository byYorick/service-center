import { Button, Image, Input, Modal, Space, Spin, Typography } from "antd";
import { notification } from "@/shared/feedback";
import { PrinterOutlined } from "@ant-design/icons";
import { useEffect, useMemo, useState } from "react";
import { getApiErrorDetail } from "@/api/errors";
import { useLabelPreview, usePrintLabel } from "@/api/hooks/usePrinting";
import type { LabelTemplate, PrintJob } from "@/api/types";

type PrintLabelButtonProps = {
  template: LabelTemplate;
  objectId: number;
  disabled?: boolean;
  /** Текст кнопки; по умолчанию «Печать этикетки». */
  label?: string;
  size?: "small" | "middle" | "large";
  type?: "default" | "primary" | "dashed" | "link" | "text";
};

function notifyPrintResult(job: PrintJob): void {
  if (job.status === "printed") {
    notification.success({ message: "Этикетка отправлена на печать" });
    return;
  }
  if (job.status === "failed") {
    notification.warning({
      message: "Задание сохранено с ошибкой",
      description: job.error || "Принтер недоступен. Повторите из журнала печати.",
    });
    return;
  }
  notification.info({ message: "Задание печати создано", description: `Статус: ${job.status}` });
}

export function PrintLabelButton({
  template,
  objectId,
  disabled,
  label = "Печать этикетки",
  size,
  type = "default",
}: PrintLabelButtonProps) {
  const [open, setOpen] = useState(false);
  const [copies, setCopies] = useState("1");
  const valid = /^(?:[1-9][0-9]?|100)$/.test(copies);
  const printLabel = usePrintLabel();
  const previewQuery = useLabelPreview(template, objectId, open);

  const previewUrl = useMemo(() => {
    if (!previewQuery.data) {
      return null;
    }
    return URL.createObjectURL(previewQuery.data);
  }, [previewQuery.data]);

  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  return (
    <>
      <Button
        icon={<PrinterOutlined />}
        disabled={disabled}
        size={size}
        type={type}
        onClick={() => {
          setCopies("1");
          setOpen(true);
        }}
      >
        {label}
      </Button>
      <Modal
        title="Печать этикетки"
        open={open}
        onCancel={() => {
          if (!printLabel.isPending) setOpen(false);
        }}
        okButtonProps={{ disabled: !valid || !previewUrl || previewQuery.isError }}
        okText="Печать"
        cancelText="Отмена"
        confirmLoading={printLabel.isPending}
        onOk={async () => {
          if (!valid || !copies || printLabel.isPending) return;
          try {
            const job = await printLabel.mutateAsync({
              template,
              object_id: objectId,
              copies: parseInt(copies, 10),
            });
            notifyPrintResult(job);
            setOpen(false);
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось напечатать этикетку"),
            });
          }
        }}
        destroyOnHidden
      >
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Space align="center">
            <Typography.Text>Копий:</Typography.Text>
            <Input
              aria-label="Количество копий"
              status={valid ? undefined : "error"}
              inputMode="numeric"
              value={copies}
              onChange={(event) => setCopies(event.target.value)}
            />
          </Space>
          {!valid && (
            <Typography.Text type="danger">Укажите от 1 до 100 целых копий</Typography.Text>
          )}
          <Typography.Text type="secondary">
            Предпросмотр 30×20 мм (без расхода этикеток)
          </Typography.Text>
          {previewQuery.isLoading ? (
            <Spin tip="Загрузка предпросмотра…">
              <div style={{ padding: 32 }} />
            </Spin>
          ) : null}
          {previewQuery.isError ? (
            <Typography.Text type="danger">
              {getApiErrorDetail(previewQuery.error, "Не удалось загрузить предпросмотр")}
            </Typography.Text>
          ) : null}
          {previewUrl ? (
            <Image
              src={previewUrl}
              alt="Предпросмотр этикетки"
              style={{
                imageRendering: "pixelated",
                maxWidth: "100%",
                background: "#f5f5f5",
                border: "1px solid #d9d9d9",
              }}
            />
          ) : null}
        </Space>
      </Modal>
    </>
  );
}
