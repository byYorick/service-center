import { Space } from "antd";
import { modal, notification } from "@/shared/feedback";
import { DOCUMENT_TYPE_LABELS, type OpenDocumentArgs } from "@/api/hooks/useDocuments";
import { getApiErrorDetail } from "@/api/errors";
import { DirectPrintButton } from "./DirectPrintButton";

export function offerDocumentPrint(
  open: (args: OpenDocumentArgs) => Promise<unknown>,
  target: OpenDocumentArgs | OpenDocumentArgs[],
): void {
  const targets = Array.isArray(target) ? target : [target];
  const single = targets.length === 1;
  const dialog = modal.confirm({
    title: single ? "Печать документа" : "Печать документов",
    content: single
      ? `«${DOCUMENT_TYPE_LABELS[targets[0].type]}»`
      : `Документов для выданных заказов — ${targets.length}`,
    okText: "Открыть PDF",
    cancelText: "Позже",
    footer: (_, { OkBtn, CancelBtn }) => (
      <Space wrap>
        <CancelBtn />
        <DirectPrintButton targets={targets} onSent={() => dialog.destroy()} />
        <OkBtn />
      </Space>
    ),
    onOk: async () => {
      const results = await Promise.allSettled(targets.map((item) => open(item)));
      const failed = results.find((result) => result.status === "rejected");
      if (failed?.status === "rejected")
        notification.error({
          message: single
            ? getApiErrorDetail(failed.reason, "Не удалось открыть документ")
            : "Не удалось открыть часть документов",
        });
    },
  });
}
