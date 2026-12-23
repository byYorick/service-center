import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import type { ListQueryParams } from "../listParams";
import { toStockSearchParams } from "./useStock";
import type {
  PaginatedLotList,
  PickPreview,
  StockLotDetail,
  StockTransferResult,
  StockTransferWrite,
  StockOpeningResult,
  StockOpeningWrite,
} from "../types";

export function useLots(params?: ListQueryParams, enabled = true) {
  return useQuery({
    queryKey: keys.lots.list(params),
    enabled,
    queryFn: async (): Promise<PaginatedLotList> => {
      const { data } = await apiClient.get<PaginatedLotList>("/lots/", {
        params: toStockSearchParams(params),
      });
      return data;
    },
  });
}

export function useLot(id: number | undefined) {
  return useQuery({
    queryKey: keys.lots.detail(id ?? 0),
    enabled: Boolean(id),
    queryFn: async (): Promise<StockLotDetail> => {
      const { data } = await apiClient.get<StockLotDetail>(`/lots/${id}/`);
      return data;
    },
  });
}

export type PickPreviewQuery = {
  quantity: string;
  warehouse: number;
  condition?: string;
  location?: number;
  available_only?: boolean;
  /** null / "service" — собственность сервиса; undefined — не передавать */
  owner?: number | null | "service";
};

/**
 * FIFO-превью по контракту: GET /lots/{id}/pick-preview/.
 * `lotId` — любая партия номенклатуры (бэкенд берёт part); обычно самая ранняя.
 */
export function useLotPickPreview(
  lotId: number | undefined,
  params: PickPreviewQuery | undefined,
  enabled = true,
) {
  return useQuery({
    queryKey: keys.lots.pickPreview(lotId ?? 0, params),
    enabled: Boolean(lotId && params?.quantity && params.warehouse && enabled),
    queryFn: async (): Promise<PickPreview> => {
      const query: Record<string, string> = {
        quantity: params!.quantity,
        warehouse: String(params!.warehouse),
      };
      if (params?.location != null) query.location = String(params.location);
      if (params?.available_only != null) query.available_only = String(params.available_only);
      if (params!.condition) {
        query.condition = params!.condition;
      }
      if (params!.owner === null || params!.owner === "service") {
        query.owner = "";
      } else if (params!.owner !== undefined) {
        query.owner = String(params!.owner);
      }
      const { data } = await apiClient.get<PickPreview>(`/lots/${lotId}/pick-preview/`, {
        params: query,
      });
      return data;
    },
  });
}

export function useCreateTransfer() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (payload: StockTransferWrite) => {
      const { data } = await post<StockTransferResult>("/stock/transfers/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.storageLocations.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}

export function useCreateWriteOff() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (payload: components["schemas"]["StockWriteOffBatch"]) => {
      const { data } = await post<StockTransferResult>("/stock/write-offs/batch/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.storageLocations.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}

export function useCreateOpeningStock() {
  const queryClient = useQueryClient();
  const post = useReplayablePost();
  return useMutation({
    mutationFn: async (payload: StockOpeningWrite) => {
      const { data } = await post<StockOpeningResult>("/stock/openings/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.stock.all });
      await queryClient.invalidateQueries({ queryKey: keys.lots.all });
      await queryClient.invalidateQueries({ queryKey: keys.storageLocations.all });
      await queryClient.invalidateQueries({ queryKey: keys.parts.all });
    },
  });
}
