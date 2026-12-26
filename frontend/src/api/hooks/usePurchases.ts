import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useReplayablePost } from "./useReplayablePost";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  LabelPrintBatchResult,
  PaginatedPurchaseList,
  PrintJob,
  Purchase,
  PurchaseUpdate,
  PurchaseVoidWrite,
  PurchaseWrite,
} from "../types";

function invalidatePurchases(client: QueryClient, changesStock = false) {
  const affected = [
    keys.purchases.all,
    keys.procurement.all,
    ...(changesStock
      ? [
          keys.stock.all,
          keys.lots.all,
          keys.cash.all,
          keys.reports.all,
          keys.parts.all,
          keys.orders.all,
        ]
      : []),
  ];
  return Promise.all(affected.map((queryKey) => client.invalidateQueries({ queryKey })));
}

export function usePurchases(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.purchases.list(params),
    enabled,
    queryFn: async ({ signal }): Promise<PaginatedPurchaseList> => {
      const { data } = await apiClient.get<PaginatedPurchaseList>("/purchases/", {
        params: toSearchParams(params),
        signal,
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

export function useCreatePurchase() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PurchaseWrite) => {
      const { data } = await post<Purchase>("/purchases/", payload);
      return data;
    },
    onSuccess: () => invalidatePurchases(queryClient),
  });
}

export function useUpdatePurchase(purchaseId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: PurchaseUpdate) => {
      const { data } = await apiClient.patch<Purchase>(`/purchases/${purchaseId}/`, payload);
      return data;
    },
    onSuccess: () => invalidatePurchases(queryClient),
  });
}

export function useDeletePurchase() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/purchases/${id}/`);
    },
    onSuccess: () => invalidatePurchases(queryClient),
  });
}

export function usePostPurchase() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await post<Purchase>(`/purchases/${id}/post/`, {});
      return data;
    },
    onSuccess: () => invalidatePurchases(queryClient, true),
  });
}

export function useVoidPurchase() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, reason }: { id: number; reason: string }) => {
      const body: PurchaseVoidWrite = { reason };
      const { data } = await post<Purchase>(`/purchases/${id}/void/`, body);
      return data;
    },
    onSuccess: () => invalidatePurchases(queryClient, true),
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
