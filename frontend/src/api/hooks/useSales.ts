import { useReplayablePost } from "./useReplayablePost";
import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  PaginatedSaleList,
  Sale,
  SaleItemAddResult,
  SaleItemWrite,
  SalePostWrite,
  SaleReturn,
  SaleReturnWrite,
  SaleUpdate,
  SaleVoidWrite,
  SaleWrite,
} from "../types";

export function useSales(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.sales.list(params),
    queryFn: async (): Promise<PaginatedSaleList> => {
      const { data } = await apiClient.get<PaginatedSaleList>("/sales/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useSale(id: number | undefined) {
  return useQuery({
    queryKey: keys.sales.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<Sale> => {
      const { data } = await apiClient.get<Sale>(`/sales/${id}/`);
      return data;
    },
  });
}

export function useCreateSale() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleWrite = {}) => {
      const { data } = await post<Sale>("/sales/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
    },
  });
}

export function useUpdateSale(saleId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleUpdate) => {
      const { data } = await apiClient.patch<Sale>(`/sales/${saleId}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
    },
  });
}

export function useDeleteSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/sales/${id}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
    },
  });
}

export function useAddSaleItem(saleId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleItemWrite) => {
      const { data } = await post<SaleItemAddResult>(`/sales/${saleId}/items/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
    },
  });
}

export function useDeleteSaleItem(saleId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (itemId: number) => {
      await apiClient.delete(`/sales/${saleId}/items/${itemId}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
    },
  });
}

async function invalidateSaleDocuments(client: QueryClient) {
  await Promise.all(
    [
      keys.sales.all,
      keys.stock.all,
      keys.lots.all,
      keys.parts.all,
      keys.cash.all,
      keys.reports.all,
    ].map((queryKey) => client.invalidateQueries({ queryKey })),
  );
}

export function usePostSale() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: SalePostWrite & { id: number }) => {
      const { data } = await post<Sale>(`/sales/${id}/post/`, payload);
      return data;
    },
    onSuccess: () => invalidateSaleDocuments(queryClient),
  });
}

export function useVoidSale() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: number; reason?: string }) => {
      const body: SaleVoidWrite = { reason: reason ?? "" };
      const { data } = await post<Sale>(`/sales/${id}/void/`, body);
      return data;
    },
    onSuccess: () => invalidateSaleDocuments(queryClient),
  });
}

export function useCreateSaleReturn(saleId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleReturnWrite) => {
      const { data } = await post<SaleReturn>(`/sales/${saleId}/returns/`, payload);
      return data;
    },
    onSuccess: () => invalidateSaleDocuments(queryClient),
  });
}
