import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  PaginatedSaleList,
  Sale,
  SaleItem,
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
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleWrite = {}) => {
      const { data } = await apiClient.post<Sale>("/sales/", payload);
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
      await queryClient.invalidateQueries({ queryKey: keys.sales.detail(saleId) });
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
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleItemWrite) => {
      const { data } = await apiClient.post<SaleItemAddResult>(`/sales/${saleId}/items/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.detail(saleId) });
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
      await queryClient.invalidateQueries({ queryKey: keys.sales.detail(saleId) });
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
    },
  });
}

export function usePostSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: SalePostWrite & { id: number }) => {
      const { data } = await apiClient.post<Sale>(`/sales/${id}/post/`, payload);
      return data;
    },
    onSuccess: async (_data, { id }) => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
      await queryClient.invalidateQueries({ queryKey: keys.sales.detail(id) });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.cash.all });
    },
  });
}

export function useVoidSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: number; reason?: string }) => {
      const body: SaleVoidWrite = { reason: reason ?? "" };
      const { data } = await apiClient.post<Sale>(`/sales/${id}/void/`, body);
      return data;
    },
    onSuccess: async (_data, { id }) => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
      await queryClient.invalidateQueries({ queryKey: keys.sales.detail(id) });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.cash.all });
    },
  });
}

export function useCreateSaleReturn(saleId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: SaleReturnWrite) => {
      const { data } = await apiClient.post<SaleReturn>(`/sales/${saleId}/returns/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.sales.detail(saleId) });
      await queryClient.invalidateQueries({ queryKey: keys.sales.all });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.cash.all });
    },
  });
}

/** TODO(слой 13): товарный чек PDF. Сейчас API — заглушка 501. */
export function useSaleReceiptPdf() {
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.get<Blob>(`/sales/${id}/receipt.pdf`, {
        responseType: "blob",
      });
      return data;
    },
  });
}

export function isSaleItemList(
  result: SaleItemAddResult,
): result is { count: number; results: SaleItem[] } {
  return typeof result === "object" && result !== null && "results" in result;
}
