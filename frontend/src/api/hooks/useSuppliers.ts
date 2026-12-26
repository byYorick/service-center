import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  PaginatedSupplierList,
  Supplier,
  SupplierMatch,
  SupplierUpdate,
  SupplierWrite,
} from "../types";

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

export function useSupplierMatches() {
  return useMutation({
    mutationFn: async (payload: SupplierMatch) => {
      const { data } = await apiClient.post<Supplier[]>("/suppliers/matches/", payload);
      return data;
    },
  });
}

function useInvalidateSuppliers() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.suppliers.all }),
      queryClient.invalidateQueries({ queryKey: keys.supplierOptions }),
    ]);
}

export function useCreateSupplier() {
  const invalidate = useInvalidateSuppliers();
  return useMutation({
    mutationFn: async (payload: SupplierWrite) => {
      const { data } = await apiClient.post<Supplier>("/suppliers/", payload);
      return data;
    },
    onSuccess: invalidate,
  });
}

export function useUpdateSupplier() {
  const invalidate = useInvalidateSuppliers();
  return useMutation({
    mutationFn: async ({ id, ...payload }: SupplierUpdate & { id: number }) => {
      const { data } = await apiClient.patch<Supplier>(`/suppliers/${id}/`, payload);
      return data;
    },
    onSuccess: invalidate,
  });
}

export function useDeactivateSupplier() {
  const invalidate = useInvalidateSuppliers();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/suppliers/${id}/`);
    },
    onSuccess: invalidate,
  });
}
