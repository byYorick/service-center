import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { PaginatedSupplierList, Supplier, SupplierUpdate, SupplierWrite } from "../types";

export function useSuppliers(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.suppliers.list(params),
    queryFn: async (): Promise<PaginatedSupplierList> => {
      const { data } = await apiClient.get<PaginatedSupplierList>("/suppliers/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useCreateSupplier() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SupplierWrite) => {
      const { data } = await apiClient.post<Supplier>("/suppliers/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.suppliers.all });
    },
  });
}

export function useUpdateSupplier() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: SupplierUpdate & { id: number }) => {
      const { data } = await apiClient.patch<Supplier>(`/suppliers/${id}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.suppliers.all });
    },
  });
}

export function useDeactivateSupplier() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/suppliers/${id}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.suppliers.all });
    },
  });
}
