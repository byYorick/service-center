import { notification, modal } from "@/shared/feedback";
import { useMutation } from "@tanstack/react-query";
import axios from "axios";
import { getApiErrorDetail } from "../errors";
import { apiClient } from "../client";
import { fetchOrderLoaners } from "./useLoaners";
import { fetchOrder } from "./useOrders";

/**
 * Типы печатных форм PDF (контракт слоя 13).
 * TODO(api-types): заменить на components["schemas"] после OpenAPI слоя 13 API.
 */
export type DocumentType =
  | "acceptance_receipt"
  | "acceptance_act"
  | "work_act"
  | "technical_conclusion"
  | "loaner_issue_act"
  | "loaner_return_act"
  | "exchange_act"
  | "sale_receipt"
  | "sale_return_waybill"
  | "consignment_usage_report"
  | "client_stock_reconciliation"
  | "teardown_act";

/** Query только для consignment_usage_report (контракт 13). */
export type DocumentQueryParams = {
  date_from?: string;
  date_to?: string;
  warehouse?: number;
};

export type OpenDocumentArgs = {
  type: DocumentType;
  id: number;
  query?: DocumentQueryParams;
};

export const DOCUMENT_TYPE_LABELS: Record<DocumentType, string> = {
  acceptance_receipt: "Квитанция о приёме",
  acceptance_act: "Акт приёмки",
  work_act: "Акт выполненных работ",
  technical_conclusion: "Техническое заключение",
  loaner_issue_act: "Акт выдачи подмены",
  loaner_return_act: "Акт возврата подмены",
  exchange_act: "Акт обмена",
  sale_receipt: "Товарный чек",
  sale_return_waybill: "Накладная на возврат",
  consignment_usage_report: "Отчёт об использовании давальческих",
  client_stock_reconciliation: "Акт сверки склада клиента",
  teardown_act: "Акт разборки",
};

/**
 * Маппинг closure_type → document_type (CLOSURE_DOCUMENT_TYPE на бэкенде).
 * declined / irreparable / пусто — не предлагать.
 */
export const CLOSURE_DOCUMENT_TYPE: Partial<Record<string, DocumentType>> = {
  repair: "work_act",
  exchange: "exchange_act",
};

export function suggestedDocumentType(closureType: string | null | undefined): DocumentType | null {
  if (!closureType) {
    return null;
  }
  return CLOSURE_DOCUMENT_TYPE[closureType] ?? null;
}

/** Документ подмены по исходу выдачи. */
export function documentTypeForLoanerResolution(
  resolution: string | null | undefined,
): DocumentType | null {
  switch (resolution) {
    case "pending":
      return "loaner_issue_act";
    case "returned":
      return "loaner_return_act";
    case "exchanged":
      return "exchange_act";
    default:
      return null;
  }
}

/**
 * Цель печати после закрытия/выдачи заказа.
 * work_act — id заказа; exchange_act — id выдачи подмены (resolution=exchanged).
 */
export function resolveClosureDocumentTarget(args: {
  closureType: string | null | undefined;
  orderId: number;
  loanerIssues?: ReadonlyArray<{ id: number; resolution: string }>;
}): OpenDocumentArgs | null {
  const type = suggestedDocumentType(args.closureType);
  if (!type) {
    return null;
  }
  if (type === "work_act") {
    return { type, id: args.orderId };
  }
  if (type === "exchange_act") {
    const issues = (args.loanerIssues ?? []).filter((row) => row.resolution === "exchanged");
    const issue = issues[issues.length - 1];
    if (!issue) {
      return null;
    }
    return { type, id: issue.id };
  }
  return null;
}

export async function fetchClosureDocumentTarget(
  orderId: number,
): Promise<OpenDocumentArgs | null> {
  const order = await fetchOrder(orderId);
  const loanerIssues =
    order.closure_type === "exchange" ? await fetchOrderLoaners(orderId) : undefined;
  return resolveClosureDocumentTarget({ orderId, closureType: order.closure_type, loanerIssues });
}

/** Относительный URL PDF (base `/api/v1`). Для отладки / будущего cookie-auth. */
export function documentPdfPath(
  type: DocumentType,
  id: number,
  query?: DocumentQueryParams,
): string {
  const params = new URLSearchParams();
  if (query?.date_from) {
    params.set("date_from", query.date_from);
  }
  if (query?.date_to) {
    params.set("date_to", query.date_to);
  }
  if (query?.warehouse != null) {
    params.set("warehouse", String(query.warehouse));
  }
  const qs = params.toString();
  return `/documents/${type}/${id}.pdf${qs ? `?${qs}` : ""}`;
}

async function detailFromBlobError(error: unknown): Promise<string | null> {
  if (!axios.isAxiosError(error) || !(error.response?.data instanceof Blob)) {
    return null;
  }
  try {
    const text = await error.response.data.text();
    const body = JSON.parse(text) as { detail?: string };
    return body.detail ?? null;
  } catch {
    return null;
  }
}

/**
 * Скачивает PDF с Bearer-токеном и открывает в новой вкладке.
 * Вкладку открываем до await — иначе браузер блокирует как popup.
 */
export function useOpenDocument() {
  return useMutation({
    mutationFn: async ({ type, id, query }: OpenDocumentArgs): Promise<string> => {
      const preview = window.open("about:blank", "_blank");
      if (preview) {
        preview.opener = null;
        try {
          preview.document.title = "Загрузка документа…";
        } catch {
          // cross-origin / empty document — игнорируем
        }
      }

      try {
        const { data } = await apiClient.get<Blob>(documentPdfPath(type, id, query), {
          responseType: "blob",
          headers: { Accept: "application/pdf" },
        });
        if (data.type.includes("application/json")) {
          const body = JSON.parse(await data.text()) as { detail?: string };
          throw new Error(body.detail || "Не удалось открыть документ");
        }
        const url = URL.createObjectURL(data);

        if (preview && !preview.closed) {
          preview.location.replace(url);
        } else {
          // Popup всё же заблокирован — скачивание в текущей вкладке.
          const anchor = document.createElement("a");
          anchor.href = url;
          anchor.download = `${type}-${id}.pdf`;
          anchor.rel = "noopener";
          document.body.appendChild(anchor);
          anchor.click();
          anchor.remove();
        }

        window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
        return url;
      } catch (error) {
        if (preview && !preview.closed) {
          preview.close();
        }
        const fromBlob = await detailFromBlobError(error);
        if (fromBlob) {
          throw new Error(fromBlob);
        }
        if (error instanceof Error) {
          throw error;
        }
        throw new Error(getApiErrorDetail(error, "Не удалось открыть документ"));
      }
    },
  });
}

/** Предложить печать после закрытия / выдачи / проведения (приёмщик не выбирает тип вручную). */
export function offerDocumentPrint(
  open: (args: OpenDocumentArgs) => Promise<unknown>,
  target: OpenDocumentArgs,
): void {
  const title = DOCUMENT_TYPE_LABELS[target.type];
  modal.confirm({
    title: "Печать документа",
    content: `Открыть «${title}» для печати?`,
    okText: "Открыть PDF",
    cancelText: "Позже",
    onOk: async () => {
      try {
        await open(target);
      } catch (error) {
        notification.error({
          message: getApiErrorDetail(error, "Не удалось открыть документ"),
        });
      }
    },
  });
}
