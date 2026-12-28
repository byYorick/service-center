import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type Diagnostic = Schemas["DiagnosticRevision"];
export type DiagnosticCreate = Schemas["DiagnosticCreate"];
export type DiagnosticEdit = Schemas["DiagnosticEdit"];
export type Approval = Schemas["Approval"];
export type ApprovalWrite = Schemas["ApprovalWrite"];
export type OrderAttachment = Schemas["OrderAttachment"];
export type DiagnosticTemplate = Schemas["DiagnosticTemplate"];
export type DiagnosticTemplateWrite = Schemas["DiagnosticTemplateWrite"];

type Collections = {
  diagnostics: Diagnostic;
  approvals: Approval;
  "estimate-changes": Schemas["EstimateChange"];
  attachments: OrderAttachment;
};

type Page<T> = { results: T[]; count: number };

export function useDiagnosticTemplates(order: number, enabled: boolean) {
  return useQuery({
    queryKey: keys.diagnostics.templates(order),
    enabled,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<DiagnosticTemplate>>(`/orders/${order}/diagnostics/templates/`, {
          params: { page_size: 200 },
          signal,
        })
      ).data,
  });
}

export function usePublishDiagnosticTemplate(order: number) {
  const post = useReplayablePost();
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: DiagnosticTemplateWrite) =>
      post(`/orders/${order}/diagnostics/templates/`, data),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.diagnostics.all }),
  });
}

export function useTechnicalList<T extends keyof Collections>(
  order: number,
  section: T,
  page: number,
  revision?: number,
) {
  return useQuery({
    queryKey: keys.diagnostics.list(order, section, page, revision),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<Collections[T]>>(`/orders/${order}/${section}/`, {
          params: { page, revision },
          signal,
        })
      ).data,
  });
}

export function useDiagnosticVersions(order: number, entry: number, page: number) {
  return useQuery({
    queryKey: keys.diagnostics.versions(order, entry, page),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<Diagnostic>>(`/orders/${order}/diagnostics/${entry}/versions/`, {
          params: { page },
          signal,
        })
      ).data,
  });
}

type TechnicalWrite =
  | { type: "entry"; data: DiagnosticCreate }
  | { type: "revision"; entry: number; data: DiagnosticEdit }
  | { type: "addendum"; data: Schemas["DiagnosticAddendum"] }
  | { type: "approval"; data: ApprovalWrite }
  | { type: "attachment"; data: FormData };

export async function uploadOrderAttachment(order: number, data: FormData) {
  return (await apiClient.post<OrderAttachment>(`/orders/${order}/attachments/`, data)).data;
}

export function useWriteTechnical(order: number) {
  const post = useReplayablePost();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (operation: TechnicalWrite) => {
      const base = `/orders/${order}/`;
      switch (operation.type) {
        case "entry":
          return post(base + "diagnostics/", operation.data);
        case "revision":
          return post(base + `diagnostics/${operation.entry}/versions/`, operation.data);
        case "addendum":
          return post(base + "diagnostics/addendum/", operation.data);
        case "approval":
          return post(base + "approvals/", operation.data);
        case "attachment":
          return apiClient.post(base + "attachments/", operation.data);
      }
    },
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.diagnostics.order(order) }),
        client.invalidateQueries({ queryKey: keys.orders.all }),
      ]);
    },
  });
}

export async function readOrderAttachment(order: number, id: number): Promise<Blob> {
  return (
    await apiClient.get<Blob>(`/orders/${order}/attachments/${id}/download/`, {
      responseType: "blob",
    })
  ).data;
}
