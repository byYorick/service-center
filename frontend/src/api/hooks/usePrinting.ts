import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useReplayablePost } from "./useReplayablePost";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  LabelPrintWrite,
  LabelTemplate,
  PaginatedPrintJobList,
  PrintJob,
  PrinterActionResult,
} from "../types";

export function usePrintJobs(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.printing.jobs(params),
    queryFn: async (): Promise<PaginatedPrintJobList> => {
      const { data } = await apiClient.get<PaginatedPrintJobList>("/print-jobs/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function usePrintLabel() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LabelPrintWrite) => {
      const { data } = await post<PrintJob>("/labels/print/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.printing.jobsAll });
    },
  });
}

/** PNG-предпросмотр этикетки (blob). Включается только при открытом модале. */
export function useLabelPreview(
  template: LabelTemplate,
  objectId: number | undefined,
  enabled: boolean,
) {
  return useQuery({
    queryKey: keys.printing.preview(template, objectId ?? 0),
    enabled: enabled && Boolean(objectId),
    staleTime: 30_000,
    queryFn: async (): Promise<Blob> => {
      const { data } = await apiClient.get<Blob>("/labels/preview/", {
        params: { template, object_id: objectId },
        responseType: "blob",
      });
      return data;
    },
  });
}

export function useRetryPrintJob() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await post<PrintJob>(`/print-jobs/${id}/retry/`, {});
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.printing.jobsAll });
    },
  });
}

export function usePrinterGapDetect() {
  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<PrinterActionResult>("/printer/gap-detect/", {});
      return data;
    },
  });
}

export function usePrinterSelfTest() {
  return useMutation({
    mutationFn: async () => {
      const { data } = await apiClient.post<PrinterActionResult>("/printer/self-test/", {});
      return data;
    },
  });
}
