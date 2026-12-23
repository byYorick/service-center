import { useReplayablePost, useReplayableWrite } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  InventoryApplyResult,
  InventoryDetail,
  InventoryItem,
  InventoryLineWrite,
  InventoryWrite,
  PaginatedInventoryItemList,
  PaginatedInventoryList,
} from "../types";

export function useInventories(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.inventories.list(params),
    queryFn: async (): Promise<PaginatedInventoryList> => {
      const { data } = await apiClient.get<PaginatedInventoryList>("/inventories/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useInventory(id: number | undefined) {
  return useQuery({
    queryKey: keys.inventories.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<InventoryDetail> => {
      const { data } = await apiClient.get<InventoryDetail>(`/inventories/${id}/`);
      return data;
    },
  });
}

export function useInventoryLines(id: number | undefined) {
  return useQuery({
    queryKey: keys.inventories.lines(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<PaginatedInventoryItemList> => {
      const { data } = await apiClient.get<PaginatedInventoryItemList>(
        `/inventories/${id}/lines/`,
        {
          params: { page_size: 200 },
        },
      );
      return data;
    },
  });
}

export function useCreateInventory() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (payload: InventoryWrite) => {
      const { data } = await post<InventoryDetail>("/inventories/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.inventories.all });
    },
  });
}

export function useUpdateInventoryLines(inventoryId: number) {
  const queryClient = useQueryClient();
  const put = useReplayableWrite("put");
  return useMutation({
    mutationFn: async (lines: InventoryLineWrite[]) => {
      const { data } = await put<InventoryItem[]>(`/inventories/${inventoryId}/lines/`, lines);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: keys.inventories.detail(inventoryId),
      });
      await queryClient.invalidateQueries({
        queryKey: keys.inventories.lines(inventoryId),
      });
    },
  });
}

export function useApplyInventory() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await post<InventoryApplyResult>(`/inventories/${id}/apply/`, {});
      return data;
    },
    onSuccess: async (_data, id) => {
      await queryClient.invalidateQueries({ queryKey: keys.inventories.all });
      await queryClient.invalidateQueries({ queryKey: keys.inventories.detail(id) });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.storageLocations.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}
