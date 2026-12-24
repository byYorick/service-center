import { DirectPrintButton } from "./DirectPrintButton";
import { Button, Space } from "antd";
import { notification } from "@/shared/feedback";
import { FilePdfOutlined } from "@ant-design/icons";
import {
  DOCUMENT_TYPE_LABELS,
  useOpenDocument,
  type DocumentQueryParams,
  type DocumentType,
} from "@/api/hooks/useDocuments";
import { getApiErrorDetail } from "@/api/errors";

type PrintDocumentButtonProps = {
  documentType: DocumentType;
  objectId: number;
  query?: DocumentQueryParams;
  /** Текст кнопки; по умолчанию — название формы. */
  label?: string;
  disabled?: boolean;
  size?: "small" | "middle" | "large";
  type?: "default" | "primary" | "dashed" | "link" | "text";
};

export function PrintDocumentButton({
  documentType,
  objectId,
  query,
  label,
  disabled,
  size,
  type = "default",
}: PrintDocumentButtonProps) {
  const openDocument = useOpenDocument();

  return (
    <Space.Compact>
      <Button
        icon={<FilePdfOutlined />}
        disabled={disabled || !objectId}
        size={size}
        type={type}
        loading={openDocument.isPending}
        onClick={async () => {
          try {
            await openDocument.mutateAsync({ type: documentType, id: objectId, query });
          } catch (error) {
            notification.error({
              message: getApiErrorDetail(error, "Не удалось открыть документ"),
            });
          }
        }}
      >
        {label ?? DOCUMENT_TYPE_LABELS[documentType]}
      </Button>
      <DirectPrintButton
        targets={[{ type: documentType, id: objectId, query }]}
        disabled={disabled || !objectId}
        size={size}
      />
    </Space.Compact>
  );
}
