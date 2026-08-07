import { useMutation, useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { DashboardReport, ReportName } from "../types";

export type ReportQueryParams = ListQueryParams & {
  date_from?: string;
  date_to?: string;
  client?: number;
  warehouse?: number;
  days?: number;
  overdue?: boolean;
  device?: number;
  site?: number;
  format?: "json" | "xlsx";
};

function reportPath(name: string): string {
  return `/reports/${name}/`;
}

/** Дашборд главной: один запрос (контракт 14). */
export function useDashboard() {
  return useQuery({
    queryKey: keys.reports.dashboard,
    queryFn: async (): Promise<DashboardReport> => {
      const { data } = await apiClient.get<DashboardReport>("/reports/dashboard/");
      return data;
    },
  });
}

/** Табличный / сводный отчёт по имени. */
export function useReport<T = unknown>(
  name: ReportName | string,
  params?: ReportQueryParams,
  enabled = true,
) {
  return useQuery({
    queryKey: keys.reports.detail(name, params),
    enabled: enabled && Boolean(name),
    queryFn: async (): Promise<T> => {
      const { data } = await apiClient.get<T>(reportPath(name), {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

function filenameFromDisposition(header: string | undefined, fallback: string): string {
  if (!header) {
    return fallback;
  }
  const utfMatch = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utfMatch?.[1]) {
    try {
      return decodeURIComponent(utfMatch[1]);
    } catch {
      return utfMatch[1];
    }
  }
  const plainMatch = /filename="?([^";]+)"?/i.exec(header);
  return plainMatch?.[1] ?? fallback;
}

function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

/** Выгрузка Excel: format=xlsx, строки совпадают с JSON. */
export function useDownloadReportXlsx() {
  return useMutation({
    mutationFn: async ({
      name,
      params,
    }: {
      name: ReportName | string;
      params?: ReportQueryParams;
    }) => {
      const response = await apiClient.get<Blob>(reportPath(name), {
        params: toSearchParams({ ...params, format: "xlsx" }),
        responseType: "blob",
      });
      const filename = filenameFromDisposition(
        response.headers["content-disposition"] as string | undefined,
        `${name}.xlsx`,
      );
      triggerBlobDownload(response.data, filename);
      return filename;
    },
  });
}
