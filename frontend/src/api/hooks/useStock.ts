import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import { OWNER_SERVICE_FILTER } from "@/shared/labels";
import type { PaginatedPartLotList, StockListResponse } from "../types";

/** owner=service в UI → пустой owner в API (собственность сервиса). */
export function toStockSearchParams(params?: ListQueryParams): Record<string, string> {
  if (!params) {
    return {};
  }
  const { owner, ...rest } = params;
  const out = toSearchParams(rest);
  if (owner === OWNER_SERVICE_FILTER) {
    out.owner = "";
  } else if (owner !== undefined && owner !== null && owner !== "") {
    out.owner = String(owner);
  }
  return out;
}

export function useStock(params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.stock.list(params),
    queryFn: async (): Promise<StockListResponse> => {
      const { data } = await apiClient.get<StockListResponse>("/stock/", {
        params: toStockSearchParams(params),
      });
      return data;
    },
  });
}

export function usePartLots(partId: number | undefined, params?: ListQueryParams) {
  return useQuery({
    queryKey: keys.partLots.list(partId ?? 0, params),
    enabled: Boolean(partId),
    queryFn: async (): Promise<PaginatedPartLotList> => {
      const { data } = await apiClient.get<PaginatedPartLotList>(`/parts/${partId}/lots/`, {
        params: toStockSearchParams(params),
      });
      return data;
    },
  });
}
