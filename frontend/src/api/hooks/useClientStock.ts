import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type {
  ClientConsignmentReport,
  ClientStockReturnWrite,
  ClientStockTransferResult,
  PaginatedClientStockMovementList,
  PaginatedClientStockRowList,
  ReceiveRemovedWrite,
  RemovedLot,
  TakeForRepairWrite,
} from "../types";

async function invalidateClientStock(
  queryClient: ReturnType<typeof useQueryClient>,
  clientId: number,
) {
  await queryClient.invalidateQueries({ queryKey: keys.clients.stockAll(clientId) });
  await queryClient.invalidateQueries({ queryKey: keys.stock.all });
  await queryClient.invalidateQueries({ queryKey: keys.lots.all });
  await queryClient.invalidateQueries({ queryKey: keys.reports.all });
}

export function useClientStock(clientId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.clients.stock(clientId ?? 0, params),
    enabled: Boolean(clientId),
    queryFn: async (): Promise<PaginatedClientStockRowList> => {
      const { data } = await apiClient.get<PaginatedClientStockRowList>(
        `/clients/${clientId}/stock/`,
        { params: toSearchParams(params) },
      );
      return data;
    },
  });
}

export function useClientStockMovements(clientId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.clients.stockMovements(clientId ?? 0, params),
    enabled: Boolean(clientId),
    queryFn: async (): Promise<PaginatedClientStockMovementList> => {
      const { data } = await apiClient.get<PaginatedClientStockMovementList>(
        `/clients/${clientId}/stock/movements/`,
        { params: toSearchParams(params) },
      );
      return data;
    },
  });
}

export function useTakeForRepair(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: TakeForRepairWrite) => {
      const { data } = await apiClient.post<ClientStockTransferResult>(
        `/clients/${clientId}/stock/take-for-repair/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateClientStock(queryClient, clientId);
      await queryClient.invalidateQueries({ queryKey: keys.orders.all });
    },
  });
}

export function useReturnClientStock(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ClientStockReturnWrite) => {
      const { data } = await apiClient.post<ClientStockTransferResult>(
        `/clients/${clientId}/stock/return/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateClientStock(queryClient, clientId);
    },
  });
}

export function useReceiveRemovedPart(clientId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: ReceiveRemovedWrite) => {
      const { data } = await apiClient.post<RemovedLot>(
        `/clients/${clientId}/stock/receive-removed/`,
        payload,
      );
      return data;
    },
    onSuccess: async () => {
      await invalidateClientStock(queryClient, clientId);
    },
  });
}

export function useClientConsignmentReport(params: ListQueryParams | undefined, enabled = true) {
  return useQuery({
    queryKey: keys.reports.clientConsignment(params),
    enabled: enabled && Boolean(params?.client),
    queryFn: async (): Promise<ClientConsignmentReport> => {
      const { data } = await apiClient.get<ClientConsignmentReport>(
        "/reports/client-consignment/",
        { params: toSearchParams(params) },
      );
      return data;
    },
  });
}
