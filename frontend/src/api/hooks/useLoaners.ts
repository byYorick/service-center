import { useReplayablePost } from "./useReplayablePost";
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
  LoanerRepair,
  LoanerRepairCreate,
  LoanerRepairPart,
  LoanerRepairPartWrite,
  LoanerRepairWork,
  LoanerRepairWorkWrite,
  LoanerReturnWrite,
  LoanerWriteOffWrite,
  LoanersOnHandPagedReport,
  OrderLoanerIssue,
  OrderLoanerIssueWrite,
  OrderLoanerListResponse,
  PaginatedLoanerItemList,
  PaginatedLoanerRepairList,
} from "../types";

async function invalidateLoanerFund(queryClient: ReturnType<typeof useQueryClient>) {
  await queryClient.invalidateQueries({ queryKey: keys.loanerItems.all });
  await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.all });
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
  await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.all });
  await queryClient.invalidateQueries({ queryKey: keys.cash.all });
  await queryClient.invalidateQueries({ queryKey: keys.reports.all });
  await queryClient.invalidateQueries({ queryKey: keys.stock.all });
  await queryClient.invalidateQueries({ queryKey: keys.lots.all });
}

export function useLoanerItems(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.loanerItems.list(params),
    enabled,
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
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LoanerItemCreate) => {
      const { data } = await post<LoanerItemList>("/loaner-items/", payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateLoanerFund(queryClient);
    },
  });
}

export function useWriteOffLoanerItem() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerWriteOffWrite & { id: number }) => {
      const { data } = await post<LoanerItem>(`/loaner-items/${id}/write-off/`, payload);
      return data;
    },
    onSuccess: async (data) => {
      await invalidateLoanerFund(queryClient);
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.detail(data.id) });
    },
  });
}

export function useLoanerRepairs(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.loanerRepairs.list(params),
    enabled,
    queryFn: async (): Promise<PaginatedLoanerRepairList> => {
      const { data } = await apiClient.get<PaginatedLoanerRepairList>("/loaner-repairs/", {
        params: toSearchParams(params),
      });
      return data;
    },
  });
}

export function useLoanerRepair(id: number | undefined) {
  return useQuery({
    queryKey: keys.loanerRepairs.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<LoanerRepair> => {
      const { data } = await apiClient.get<LoanerRepair>(`/loaner-repairs/${id}/`);
      return data;
    },
  });
}

export function useCreateLoanerRepair() {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LoanerRepairCreate) => {
      const { data } = await post<LoanerRepair>("/loaner-repairs/", payload);
      return data;
    },
    onSuccess: async (data) => {
      await invalidateLoanerFund(queryClient);
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.detail(data.id) });
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.detail(data.item) });
    },
  });
}

export function useAddLoanerRepairPart(repairId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LoanerRepairPartWrite) => {
      const { data } = await post<LoanerRepairPart>(`/loaner-repairs/${repairId}/parts/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.detail(repairId) });
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
    },
  });
}

export function useDeleteLoanerRepairPart(repairId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (partId: number) => {
      await apiClient.delete(`/loaner-repairs/${repairId}/parts/${partId}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.detail(repairId) });
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.all });
    },
  });
}

export function useAddLoanerRepairWork(repairId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: LoanerRepairWorkWrite) => {
      const { data } = await post<LoanerRepairWork>(`/loaner-repairs/${repairId}/works/`, payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.detail(repairId) });
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.all });
    },
  });
}

export function useDeleteLoanerRepairWork(repairId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (workId: number) => {
      await apiClient.delete(`/loaner-repairs/${repairId}/works/${workId}/`);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.detail(repairId) });
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.all });
    },
  });
}

export function usePostLoanerRepair(action: "post" | "void" = "post") {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const { data } = await post<LoanerRepair>(`/loaner-repairs/${id}/${action}/`, {});
      return data;
    },
    onSuccess: async (data) => {
      await invalidateLoanerFund(queryClient);
      await queryClient.invalidateQueries({ queryKey: keys.loanerRepairs.detail(data.id) });
      await queryClient.invalidateQueries({ queryKey: keys.loanerItems.detail(data.item) });
    },
  });
}

export function useDeleteLoanerRepair() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      await apiClient.delete(`/loaner-repairs/${id}/`);
    },
    onSuccess: async () => {
      await invalidateLoanerFund(queryClient);
    },
  });
}

export async function fetchOrderLoaners(
  orderId: number,
  params?: ListQueryParams,
): Promise<OrderLoanerIssue[]> {
  const { data } = await apiClient.get<OrderLoanerListResponse | OrderLoanerIssue[]>(
    `/orders/${orderId}/loaners/`,
    { params: toSearchParams(params) },
  );
  return Array.isArray(data) ? data : data.results;
}

export function useOrderLoaners(orderId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.orders.loaners(orderId ?? 0, params),
    enabled: Boolean(orderId),
    queryFn: () => fetchOrderLoaners(orderId!, params),
  });
}

export function useIssueOrderLoaner(orderId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: OrderLoanerIssueWrite) => {
      const { data } = await post<OrderLoanerIssue>(`/orders/${orderId}/loaners/`, payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderLoaners(queryClient, orderId);
    },
  });
}

export function useReturnLoanerIssue(orderId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerReturnWrite & { id: number }) => {
      const { data } = await post<LoanerIssueActionResult>(`/loaner-issues/${id}/return/`, payload);
      return data;
    },
    onSuccess: async () => {
      await invalidateOrderLoaners(queryClient, orderId);
    },
  });
}

export function useExchangeLoanerIssue(orderId: number) {
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerExchangeWrite & { id: number }) => {
      const { data } = await post<LoanerIssueActionResult>(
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
  const post = useReplayablePost();
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, ...payload }: LoanerLostWrite & { id: number }) => {
      const { data } = await post<LoanerIssueActionResult>(`/loaner-issues/${id}/lost/`, payload);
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
