import { LabelOptions, type Options } from "@/pages/printing/LabelOptions";
import { Alert, Button, Col, Input, Modal, Row, Space, Spin, Typography } from "antd";
import { PrinterOutlined, ReloadOutlined } from "@ant-design/icons";
import { useState, type ReactNode } from "react";
import { getApiErrorDetail } from "@/api/errors";
import {
  usePartLabelImage,
  usePartLabelPrint,
  usePrinterSettings,
  useSavePrinter,
} from "@/api/hooks/usePrinting";
import type { Part, PartLabelLine, PartLabelPrint } from "@/api/types";
import { useAuth } from "@/auth/useAuth";
import { notification } from "@/shared/feedback";

type Props = {
  media: PartLabelPrint["media"];
  formatField: ReactNode;
  part: Part;
  lines: PartLabelLine[];
  addressField: ReactNode;
  onEdit: () => void;
  onClose: () => void;
  copies: string;
  setCopies: (value: string) => void;
};

export function PartLabelPrintDialog({
  media,
  formatField,
  part,
  lines,
  addressField,
  onEdit,
  onClose,
  copies,
  setCopies,
}: Props) {
  const { role } = useAuth();
  const [selecting, setSelecting] = useState(false);

  const preview = usePartLabelImage(part.id, lines, media);
  const print = usePartLabelPrint(part.id);
  const settings = usePrinterSettings(selecting && role === "admin");
  const [draft, setDraft] = useState<Options>();
  const save = useSavePrinter();

  const device = preview.data?.device;
  const busy = print.isPending || save.isPending;
  const validCopies = /^(?:[1-9][0-9]?|100)$/.test(copies);
  const printerReady = preview.isSuccess;
  const disabled =
    busy ||
    selecting ||
    !validCopies ||
    !printerReady ||
    !lines.length ||
    preview.isFetching ||
    preview.isError;
  function refresh() {
    print.reset();
    void preview.refetch();
  }
  function send() {
    if (disabled || device == null || !copies) return;
    print.mutate(
      { media, lines, device, copies: Number(copies) },
      {
        onSuccess: (job) => {
          if (job.status === "printed") {
            notification.success({
              message: `Этикетки отправлены в «${device}»`,
              description: `Количество — ${copies} шт.`,
            });
            onClose();
          }
        },
      },
    );
  }
  return (
    <Modal
      title={"Печать этикетки · " + media.replace("x", " × ") + " мм"}
      open
      centered
      width={Math.min(740, window.innerWidth - 24)}
      onCancel={onClose}
      closable={!busy}
      maskClosable={!busy}
      keyboard={!busy}
      styles={{
        body: { maxHeight: "calc(100dvh - 190px)", overflowY: "auto", overflowX: "hidden" },
      }}
      footer={
        <Space wrap>
          <Button disabled={busy} onClick={onClose}>
            Закрыть
          </Button>
          <Button disabled={busy} onClick={onEdit}>
            Изменить макет
          </Button>
          <Button
            type="primary"
            aria-label="Печать"
            icon={<PrinterOutlined aria-hidden />}
            disabled={disabled}
            loading={print.isPending}
            onClick={send}
          >
            Печать
          </Button>
        </Space>
      }
    >
      <fieldset disabled={busy} className="label-options">
        {formatField}
      </fieldset>
      <Row gutter={[16, 12]} style={{ marginTop: 16 }}>
        <Col xs={24} md={12}>
          <div className="label-preview" data-media={media}>
            {!lines.length ? (
              <Alert type="warning" message="Добавьте текст в макет" />
            ) : preview.isError ? (
              <Alert
                type="error"
                message={getApiErrorDetail(preview.error, "Не удалось загрузить макет")}
              />
            ) : preview.data ? (
              <img alt="Предпросмотр этикетки" src={`data:image/png;base64,${preview.data.png}`} />
            ) : (
              <Spin />
            )}
          </div>
          <Typography.Text strong style={{ overflowWrap: "anywhere" }}>
            {part.name}
          </Typography.Text>
          <br />
          <Typography.Text type="secondary">{part.article}</Typography.Text>
        </Col>
        <Col xs={24} md={12}>
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <div>
              <Typography.Text type="secondary">Принтер этикеток</Typography.Text>
              <div style={{ overflowWrap: "anywhere" }}>
                <Typography.Text strong>
                  {device || (preview.isFetching ? "Проверка…" : "Не выбран")}
                </Typography.Text>
              </div>
              <Space wrap>
                {role === "admin" && (
                  <Button
                    size="small"
                    type="link"
                    style={{ paddingLeft: 0 }}
                    disabled={busy}
                    onClick={() => {
                      setSelecting(!selecting);

                      setDraft(undefined);
                      save.reset();
                    }}
                  >
                    {selecting ? "Отмена" : "Настроить принтер"}
                  </Button>
                )}
                <Button
                  size="small"
                  type="text"
                  icon={<ReloadOutlined />}
                  disabled={busy}
                  onClick={() => {
                    if (selecting) void settings.refetch();
                    if (lines.length) refresh();
                  }}
                >
                  Обновить
                </Button>
              </Space>
            </div>
            {selecting &&
              (settings.isLoading ? (
                <Spin />
              ) : settings.isError || !settings.data ? (
                <Alert type="warning" message="Не удалось загрузить параметры печати" />
              ) : (
                <Space direction="vertical" style={{ width: "100%" }}>
                  <LabelOptions
                    value={draft ?? settings.data.options}
                    disabled={busy}
                    onChange={setDraft}
                  />
                  <Typography.Text type="secondary">
                    Настройки действуют для всех этикеток на сервере.
                  </Typography.Text>
                  <Button
                    loading={save.isPending}
                    disabled={!draft || busy}
                    onClick={() =>
                      draft &&
                      save.mutate(draft, {
                        onSuccess: () => {
                          setSelecting(false);
                          refresh();
                        },
                      })
                    }
                  >
                    Сохранить принтер
                  </Button>
                  {save.isError && <Alert type="error" message={getApiErrorDetail(save.error)} />}
                </Space>
              ))}
            {!selecting && preview.data && !device && (
              <Alert
                type="warning"
                message={
                  role === "admin"
                    ? "Укажите устройство в LABEL_PRINTER_DEVICE на сервере."
                    : "Попросите администратора настроить принтер этикеток."
                }
              />
            )}
            {!busy && addressField}
            <div>
              <Typography.Text>Количество копий</Typography.Text>
              <br />
              <Input
                aria-label="Количество копий"
                inputMode="numeric"
                style={{ width: 90 }}
                value={copies}
                onChange={(e) => setCopies(e.target.value)}
                disabled={busy}
                status={validCopies ? undefined : "error"}
              />
              <Typography.Text type="secondary"> от 1 до 100</Typography.Text>
            </div>
          </Space>
        </Col>
      </Row>
      {(print.isError || print.data?.status === "failed") && (
        <Alert
          style={{ marginTop: 12 }}
          type="error"
          showIcon
          message={
            print.data?.error || getApiErrorDetail(print.error, "Проверьте очередь перед повтором.")
          }
          description={
            print.data?.status === "failed" ? "Задание сохранено в журнале печати." : undefined
          }
        />
      )}
    </Modal>
  );
}
