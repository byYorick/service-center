import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  ClientWarehouseUpdate,
  ClientWarehouseWrite,
  PaginatedWarehouseList,
  Warehouse,
} from "../types";

export function useClientWarehouses(clientId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.clients.warehouses(clientId ?? 0, params),
    enabled: Boolean(clientId),
    queryFn: async (): Promise<PaginatedWarehouseList> => {
      const { data } = await apiClient.get<PaginatedWarehouseList>(
        `/clients/${clientId}/warehouses/`,
        { params: toSearchParams(params) },
      );
      return data;
    },
  });
}

export function useWarehouses(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.warehouses.list(params),
    queryFn: async (): Promise<PaginatedWarehouseList> => {
      const { data } = await apiClient.get<PaginatedWarehouseList>("/warehouses/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useCreateClientWarehouse(clientId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ClientWarehouseWrite) => {
      const { data } = await post<Warehouse>(`/clients/${clientId}/warehouses/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.warehouses.all });
    },
  });
}

export function useUpdateClientWarehouse(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      warehouseId,
      ...payload
    }: ClientWarehouseUpdate & { warehouseId: number }) => {
      const { data } = await apiClient.patch<Warehouse>(
        `/clients/${clientId}/warehouses/${warehouseId}/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.warehouses.all });
    },
  });
}

export function useDeactivateClientWarehouse(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (warehouseId: number) => {
      await apiClient.delete(`/clients/${clientId}/warehouses/${warehouseId}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.clients.all });
      await queryClient.invalidateQueries({ queryKey: keys.warehouses.all });
    },
  });
}
