import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  CashManualWrite,
  CashReverseWrite,
  CashShiftReport,
  CashTransaction,
  PaginatedCashTransactionList,
} from "../types";

async function invalidateCash(queryClient: ReturnType<typeof useQueryClient>) {
  await queryClient.invalidateQueries({ queryKey: keys.cash.all });
  await queryClient.invalidateQueries({ queryKey: keys.reports.all });
}

export function useCashTransactions(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.cash.list(params),
    queryFn: async (): Promise<PaginatedCashTransactionList> => {
      const { data } = await apiClient.get<PaginatedCashTransactionList>("/cash/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useCreateCashManual() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: CashManualWrite) => {
      const { data } = await post<CashTransaction>("/cash/manual/", payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateCash(queryClient);
    },
  });
}

export function useReverseCash() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: CashReverseWrite & { id: number }) => {
      const { data } = await post<CashTransaction>(`/cash/${id}/reverse/`, payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateCash(queryClient);
    },
  });
}

export function useCashShiftReport(params?: { date_from?: string; date_to?: string }) {
  return useQuery({
    queryKey: keys.reports.cashShift(params),
    queryFn: async (): Promise<CashShiftReport> => {
      const { data } = await apiClient.get<CashShiftReport>("/reports/cash-shift/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}
