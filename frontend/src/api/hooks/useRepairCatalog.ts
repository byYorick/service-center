import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type Alternative = Schemas["Alternative"];
export type AlternativeWrite = Schemas["AlternativeWrite"];
export type AlternativeReview = Schemas["AlternativeReview"];
export type RepairKit = Schemas["Kit"];
export type KitWrite = Schemas["KitWrite"];
type Page<Row> = { results: Row[]; count: number };

export function useAlternatives(
  part: number,
  page: number,
  replacement?: number,
  board?: number | null,
) {
  const params = { part, page, replacement, board };
  return useQuery({
    queryKey: keys.repairCatalog.list("part-alternatives", params),
    enabled: part > 0,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Page<Alternative>>("/part-alternatives/", {
          params,
          signal,
        })
      ).data,
  });
}

export function useSaveAlternative(part: number, alternative?: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (data: AlternativeWrite) => {
      if (alternative === undefined) {
        return (await apiClient.post<Alternative>("/part-alternatives/", { ...data, part })).data;
      }
      const { status, source, conditions } = data;
      return (
        await apiClient.put<Alternative>(`/part-alternatives/${alternative}/`, {
          status,
          source,
          conditions,
        } satisfies AlternativeReview)
      ).data;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.repairCatalog.all }),
  });
}

export function useRepairKits(search: string, page: number) {
  return useQuery({
    queryKey: keys.repairCatalog.list("repair-kits", { search, page }),
    queryFn: async ({ signal }) =>
      (await apiClient.get<Page<RepairKit>>("/repair-kits/", { params: { search, page }, signal }))
        .data,
  });
}

export function useKitAvailability(id: number) {
  return useQuery({
    queryKey: keys.repairCatalog.list("availability", { id }),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Schemas["KitAvailability"][]>(`/repair-kits/${id}/availability/`, {
          signal,
        })
      ).data,
    staleTime: 0,
  });
}

export function usePublishKit() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: KitWrite) => apiClient.post<RepairKit>("/repair-kits/", data),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.repairCatalog.all }),
  });
}

export function useApplyKit(order?: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (kit: number) => apiClient.post(`/orders/${order}/repair-kits/`, { kit }),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.orders.requirements(order!) }),
  });
}
