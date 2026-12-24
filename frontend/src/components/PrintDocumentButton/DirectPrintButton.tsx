import { Button, Tooltip, type ButtonProps } from "antd";
import { PrinterOutlined } from "@ant-design/icons";
import { getApiErrorDetail } from "@/api/errors";
import {
  DOCUMENT_TYPE_LABELS,
  usePrintDocument,
  type OpenDocumentArgs,
} from "@/api/hooks/useDocuments";
import { useDocumentPrinter } from "@/api/hooks/usePrinting";
import { notification } from "@/shared/feedback";

type Props = {
  targets: OpenDocumentArgs[];
  size?: ButtonProps["size"];
  disabled?: boolean;
  onSent?: () => void;
};

export function DirectPrintButton({ targets, size, disabled, onSent }: Props) {
  const { data } = useDocumentPrinter();
  const action = usePrintDocument();
  const queue = data?.queue;
  if (!queue || !targets.length) return null;
  const description =
    targets.length === 1
      ? DOCUMENT_TYPE_LABELS[targets[0].type]
      : `Документов к печати — ${targets.length}`;
  const title = `${description} · Печать на «${queue}»`;
  async function send(printer: string) {
    let sent = 0;
    try {
      for (const target of targets) {
        await action.mutateAsync({ target, queue: printer });
        sent++;
      }
      notification.success({
        message: `Отправлено в очередь «${printer}»`,
        description: description,
      });
      onSent?.();
    } catch (error) {
      notification.error({
        message: getApiErrorDetail(error, "Не удалось передать документ на печать"),
        description:
          targets.length > 1
            ? `Передано документов — ${sent} из ${targets.length}. Проверьте очередь перед повтором.`
            : "Перед повтором проверьте очередь Windows.",
      });
      if (sent) onSent?.();
    }
  }
  return (
    <Tooltip title={title}>
      <Button
        aria-label={title}
        icon={<PrinterOutlined />}
        size={size}
        loading={action.isPending}
        disabled={disabled}
        onClick={() => void send(queue)}
      >
        {onSent ? "Печать" : null}
      </Button>
    </Tooltip>
  );
}
