import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { ClientReceipt, ClientReceiptWrite, PaginatedClientReceiptList } from "../types";

export function useClientReceipts(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.clientReceipts.list(params),
    queryFn: async (): Promise<PaginatedClientReceiptList> => {
      const { data } = await apiClient.get<PaginatedClientReceiptList>("/client-receipts/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useClientReceipt(id: number | undefined) {
  return useQuery({
    queryKey: keys.clientReceipts.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<ClientReceipt> => {
      const { data } = await apiClient.get<ClientReceipt>(`/client-receipts/${id}/`);
      return data;
    },
  });
}

export function useCreateClientReceipt() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ClientReceiptWrite) => {
      const { data } = await post<ClientReceipt>("/client-receipts/", payload);
      return data;
    },
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: keys.clientReceipts.all });
      await queryClient.invalidateQueries({ queryKey: keys.reports.all });
      await queryClient.invalidateQueries({ queryKey: keys.clients.stockAll(data.client) });
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
      await queryClient.invalidateQueries({ queryKey: keys.storageLocations.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
    },
  });
}
