import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  LoanerExchangeWrite,
  LoanerIssueActionResult,
  LoanerItem,
  LoanerItemCreate,
  LoanerItemList,
  LoanerLostWrite,
  LoanerReturnFromRepairWrite,
  LoanerReturnWrite,
  LoanerWriteOffWrite,
  LoanersOnHandPagedReport,
  OrderLoanerIssue,
  OrderLoanerIssueWrite,
  OrderLoanerListResponse,
  PaginatedLoanerItemList,
} from "../types";

async function invalidateLoanerFund(queryClient: ReturnType<typeof useQueryClient>) {
  await queryClient.invalidateQueries({ queryKey: keys.loanerItems.all });
  await queryClient.invalidateQueries({ queryKey: keys.reports.all });
  await queryClient.invalidateQueries({ queryKey: keys.stock.all });
  await queryClient.invalidateQueries({ queryKey: keys.lots.all });
}

async function invalidateOrderLoaners(
  queryClient: ReturnType<typeof useQueryClient>,
  orderId: number,
) {
  await queryClient.invalidateQueries({ queryKey: keys.orders.loanersAll(orderId) });
  await queryClient.invalidateQueries({ queryKey: keys.orders.detail(orderId) });
  await queryClient.invalidateQueries({ queryKey: keys.orders.all });
  await queryClient.invalidateQueries({ queryKey: keys.orders.paymentsAll(orderId) });
  await queryClient.invalidateQueries({ queryKey: keys.loanerItems.all });
  await queryClient.invalidateQueries({ queryKey: keys.loanerIssues.all });
  await queryClient.invalidateQueries({ queryKey: keys.cash.all });
  await queryClient.invalidateQueries({ queryKey: keys.reports.all });
  await queryClient.invalidateQueries({ queryKey: keys.stock.all });
  await queryClient.invalidateQueries({ queryKey: keys.lots.all });
}

export function useLoanerItems(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.loanerItems.list(params),
    queryFn: async (): Promise<PaginatedLoanerItemList> => {
      const { data } = await apiClient.get<PaginatedLoanerItemList>("/loaner-items/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useLoanerItem(id: number | undefined) {
  return useQuery({
    queryKey: keys.loanerItems.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<LoanerItem> => {
      const { data } = await apiClient.get<LoanerItem>(`/loaner-items/${id}/`);
      return data;
    },
  });
}

export function useCreateLoanerItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LoanerItemCreate) => {
      const { data } = await apiClient.post<LoanerItemList>("/loaner-items/", payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateLoanerFund(queryClient);
    },
  });
}

export function useSendLoanerToRepair() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await apiClient.post<LoanerItem>(`/loaner-items/${id}/send-to-repair/`, {});
      return data;
    },
    onSuccess: async (data) => {
      await invalidateLoanerFund(queryClient);
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.detail(data.id) });
    },
  });
}

export function useReturnLoanerFromRepair() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerReturnFromRepairWrite & { id: number }) => {
      const { data } = await apiClient.post<LoanerItem>(
        `/loaner-items/${id}/return-from-repair/`,
        payload,
      );
      return data;
    },
    onSuccess: async (data) => {
      await invalidateLoanerFund(queryClient);
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.detail(data.id) });
    },
  });
}

export function useWriteOffLoanerItem() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerWriteOffWrite & { id: number }) => {
      const { data } = await apiClient.post<LoanerItem>(`/loaner-items/${id}/write-off/`, payload);
      return data;
    },
    onSuccess: async (data) => {
      await invalidateLoanerFund(queryClient);
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.detail(data.id) });
    },
  });
}

export function useOrderLoaners(orderId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.orders.loaners(orderId ?? 0, params),
    enabled: Boolean(orderId),
    queryFn: async (): Promise<OrderLoanerIssue[]> => {
      const { data } = await apiClient.get<OrderLoanerListResponse | OrderLoanerIssue[]>(
        `/orders/${orderId}/loaners/`,
        { params: toSearchParams(params) },
      );
      if (Array.isArray(data)) {
        return data;
      }
      return data.results;
    },
  });
}

export function useIssueOrderLoaner(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderLoanerIssueWrite) => {
      const { data } = await apiClient.post<OrderLoanerIssue>(
        `/orders/${orderId}/loaners/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderLoaners(queryClient, orderId);
    },
  });
}

export function useReturnLoanerIssue(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerReturnWrite & { id: number }) => {
      const { data } = await apiClient.post<LoanerIssueActionResult>(
        `/loaner-issues/${id}/return/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderLoaners(queryClient, orderId);
    },
  });
}

export function useExchangeLoanerIssue(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerExchangeWrite & { id: number }) => {
      const { data } = await apiClient.post<LoanerIssueActionResult>(
        `/loaner-issues/${id}/exchange/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderLoaners(queryClient, orderId);
    },
  });
}

export function useLostLoanerIssue(orderId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerLostWrite & { id: number }) => {
      const { data } = await apiClient.post<LoanerIssueActionResult>(
        `/loaner-issues/${id}/lost/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderLoaners(queryClient, orderId);
    },
  });
}

/** Есть ли незакрытая выдача подмены (для предупреждения при выдаче заказа, BR-16). */
export function usePendingLoanerWarning(orderId: number | undefined): {
  hasPending: boolean;
  pendingCount: number;
} {
  const query = useOrderLoaners(orderId);
  const pendingCount = (query.data ?? []).filter((row) => row.resolution === "pending").length;
  return { hasPending: pendingCount > 0, pendingCount };
}

export function useLoanersOnHandReport(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.reports.loanersOnHand(params),
    queryFn: async (): Promise<LoanersOnHandPagedReport> => {
      const { data } = await apiClient.get<LoanersOnHandPagedReport>("/reports/loaners-on-hand/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}
