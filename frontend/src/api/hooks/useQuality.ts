import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";

type Schemas = components["schemas"];
export type QualityProtocol = Schemas["QualityProtocol"];
export type QualityTemplate = Schemas["QualityTemplate"];
export type QualityResult = Schemas["QualityResult"];
export type ProtocolWrite = Schemas["ProtocolWrite"];
export type TemplateWrite = Schemas["TemplateWrite"];
export type RepairCase = Schemas["RepairCase"];
export type RepairCaseWrite = Schemas["RepairCaseWrite"];
type Page<Row> = { results: Row[]; count: number };

export function useQualityProtocols(order: number, page: number) {
  return useQuery({
    queryKey: keys.quality.protocols(order, page),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<QualityProtocol>>(`/orders/${order}/quality/`, {
          params: { page },
          signal,
        })
      ).data,
  });
}

export function useQualityTemplates(order: number) {
  return useQuery({
    queryKey: [...keys.quality.templates, order],
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<QualityTemplate>>("/quality/templates/", {
          params: { page_size: 200, order },
          signal,
        })
      ).data,
  });
}

export function useRepairCases(params: ListQueryParams) {
  return useQuery({
    queryKey: keys.quality.casesList(params),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<RepairCase>>("/repair-cases/", {
          params: toSearchParams(params),
          signal,
        })
      ).data,
  });
}

export function useSaveProtocol(order: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (data: ProtocolWrite) =>
      (await apiClient.post<QualityProtocol>(`/orders/${order}/quality/`, data)).data,
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.quality.protocols(order) }),
        client.invalidateQueries({ queryKey: keys.orders.all }),
      ]);
    },
  });
}

export function usePublishTemplate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (data: TemplateWrite) => apiClient.post("/quality/templates/", data),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.quality.templates }),
  });
}

export function usePublishRepairCase(order: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (data: RepairCaseWrite) =>
      (await apiClient.post<RepairCase>(`/orders/${order}/repair-case/`, data)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: keys.quality.cases }),
  });
}
