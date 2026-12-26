import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useReplayablePost } from "./useReplayablePost";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  LabelPrintBatchResult,
  LabelPrintWrite,
  PartLabelImage,
  PartLabelLine,
  PartLabelPrint,
  LabelTemplate,
  PaginatedPrintJobList,
  PrintJob,
  PrinterActionResult,
  PrinterSettings,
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

export function usePrintIntakeLabels() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ ids, key }: { ids: number[]; key: string }) => {
      const items = ids.map((id) => ({ template: "order", object_id: id, copies: 1 }));
      const { data } = await apiClient.post<LabelPrintBatchResult>(
        "/labels/print-batch/",
        { items },
        { headers: { "Idempotency-Key": `intake-labels-${key}` } },
      );
      return data.results;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: keys.printing.jobsAll }),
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

export function usePrinterSettings(enabled: boolean) {
  return useQuery({
    queryKey: keys.printing.printer,
    enabled,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: async ({ signal }) =>
      (await apiClient.get<PrinterSettings>("/printer/settings/", { signal })).data,
  });
}

export function useSavePrinter() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (options: PrinterSettings["options"]) =>
      (await apiClient.put<PrinterSettings>("/printer/settings/", { options })).data,
    onSuccess: (settings) => {
      client.setQueryData(keys.printing.printer, settings);
    },
  });
}

export type PrinterCommand = "gap-detect" | "self-test" | "test-label";

export function usePrinterCommand() {
  const post = useReplayablePost();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (command: PrinterCommand) =>
      (await post<PrinterActionResult>(`/printer/${command}/`, {})).data,
    onSuccess: (_, command) => {
      if (command === "test-label") {
        void client.invalidateQueries({ queryKey: keys.printing.jobsAll });
      }
    },
  });
}

export function usePartLabelImage(
  partId: number,
  lines: PartLabelLine[],
  media: PartLabelPrint["media"],
  editing = false,
) {
  return useQuery({
    queryKey: keys.printing.partLabel(partId, [media, ...lines]),
    enabled: lines.length > 0,
    retry: false,
    gcTime: 0,
    queryFn: async ({ signal }) => {
      if (editing) {
        await new Promise((resolve) => setTimeout(resolve, 180));
        signal.throwIfAborted();
      }
      return (
        await apiClient.post<PartLabelImage>(
          `/labels/parts/${partId}/preview/`,
          { lines, media },
          { signal },
        )
      ).data;
    },
  });
}

export function usePartLabelPrint(partId: number) {
  const post = useReplayablePost();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PartLabelPrint) =>
      (await post<PrintJob>(`/labels/parts/${partId}/print/`, payload)).data,
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.printing.jobsAll });
    },
  });
}
