import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";

type Schemas = components["schemas"];
export type StorageLocation = Schemas["StorageLocation"];
export type StorageLocationWrite = Schemas["StorageLocationWrite"];
export type LocationContents = Schemas["LocationContents"];
export type LotLocation = Schemas["LotLocation"];
export type QuarantineRelease = Schemas["QuarantineRelease"];

export function useStorageLocations(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.storageLocations.list(params),
    enabled,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Schemas["PaginatedStorageLocationList"]>("/storage-locations/", {
          params: toSearchParams(params),
          signal,
        })
      ).data,
  });
}

export async function readStorageLocation(id: number) {
  return (await apiClient.get<StorageLocation>(`/storage-locations/${id}/`)).data;
}

export function useStorageLocation(id?: number) {
  return useQuery({
    queryKey: keys.storageLocations.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: () => readStorageLocation(id ?? 0),
  });
}

export function useLocationContents(id: number, page: number) {
  return useQuery({
    queryKey: keys.storageLocations.contents(id, page),
    enabled: id > 0,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Schemas["PaginatedLocationContentsList"]>(
          `/storage-locations/${id}/contents/`,
          { params: { page }, signal },
        )
      ).data,
  });
}

export function useLotLocations(id?: number) {
  return useQuery({
    queryKey: keys.lots.locations(id ?? 0),
    enabled: Boolean(id),
    queryFn: async ({ signal }) =>
      (await apiClient.get<LotLocation[]>(`/lots/${id}/locations/`, { signal })).data,
  });
}

export function useSaveStorageLocation() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (data: StorageLocationWrite | { id: number; name: string }) => {
      if ("id" in data) {
        await apiClient.patch(`/storage-locations/${data.id}/`, { name: data.name });
      } else {
        await post("/storage-locations/", data);
      }
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.storageLocations.all });
    },
  });
}

export function useReleaseQuarantine() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (payload: QuarantineRelease) =>
      (await post<Schemas["StockTransferResponse"]>("/stock/quarantine-releases/", payload)).data,
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: keys.storageLocations.all }),
        queryClient.invalidateQueries({ queryKey: keys.stock.all }),
        queryClient.invalidateQueries({ queryKey: keys.lots.all }),
        queryClient.invalidateQueries({ queryKey: keys.parts.all }),
      ]);
    },
  });
}
