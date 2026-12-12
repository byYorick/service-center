import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  LabelPrintBatchResult,
  PaginatedPendingPurchaseItemList,
  PaginatedPurchaseList,
  PendingPurchaseItem,
  PrintJob,
  Purchase,
  PurchaseUpdate,
  PurchaseVoidWrite,
  PurchaseWrite,
} from "../types";

export function usePurchases(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.purchases.list(params),
    queryFn: async (): Promise<PaginatedPurchaseList> => {
      const { data } = await apiClient.get<PaginatedPurchaseList>("/purchases/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function usePurchase(id: number | undefined) {
  return useQuery({
    queryKey: keys.purchases.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<Purchase> => {
      const { data } = await apiClient.get<Purchase>(`/purchases/${id}/`);
      return data;
    },
  });
}

export function usePendingPurchasesForOrder(orderId: number | undefined) {
  return useQuery({
    queryKey: keys.purchases.pendingForOrder(orderId ?? 0),
    enabled: Boolean(orderId),
    queryFn: async (): Promise<PaginatedPendingPurchaseItemList | PendingPurchaseItem[]> => {
      const { data } = await apiClient.get<
        PaginatedPendingPurchaseItemList | PendingPurchaseItem[]
      >(`/purchases/pending-for-order/${orderId}/`);
      return data;
    },
  });
}

export function useCreatePurchase() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PurchaseWrite) => {
      const { data } = await apiClient.post<Purchase>("/purchases/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.purchases.all });
      await queryClient.invalidateQueries({ queryKey: keys.procurement.all });
    },
  });
}

export function useUpdatePurchase(purchaseId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PurchaseUpdate) => {
      const { data } = await apiClient.patch<Purchase>(`/purchases/${purchaseId}/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.purchases.all });
      await queryClient.invalidateQueries({ queryKey: keys.procurement.all });
      await queryClient.invalidateQueries({
        queryKey: keys.purchases.detail(purchaseId),
      });
    },
  });
}

export function useDeletePurchase() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/purchases/${id}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.purchases.all });
      await queryClient.invalidateQueries({ queryKey: keys.procurement.all });
    },
  });
}

export function usePostPurchase() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.post<Purchase>(`/purchases/${id}/post/`, {});
      return data;
    },
    onSuccess: async (_data, id) => {
      await queryClient.invalidateQueries({ queryKey: keys.purchases.all });
      await queryClient.invalidateQueries({ queryKey: keys.procurement.all });
      await queryClient.invalidateQueries({ queryKey: keys.purchases.detail(id) });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
    },
  });
}

export function useVoidPurchase() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: number; reason?: string }) => {
      const body: PurchaseVoidWrite = { reason: reason ?? "" };
      const { data } = await apiClient.post<Purchase>(`/purchases/${id}/void/`, body);
      return data;
    },
    onSuccess: async (_data, { id }) => {
      await queryClient.invalidateQueries({ queryKey: keys.purchases.all });
      await queryClient.invalidateQueries({ queryKey: keys.procurement.all });
      await queryClient.invalidateQueries({ queryKey: keys.purchases.detail(id) });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
    },
  });
}

/** Печать этикеток всех партий проведённой закупки (делегирует в print_batch). */
export function usePrintPurchaseLabels() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.post<LabelPrintBatchResult | PrintJob[]>(
        `/purchases/${id}/print-labels/`,
        {},
      );
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.printing.jobsAll });
    },
  });
}
