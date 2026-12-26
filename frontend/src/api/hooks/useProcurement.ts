import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { Purchase } from "../types";

type Schemas = components["schemas"];
export type Deficit = Schemas["Deficit"];
export type SupplierOffer = Schemas["SupplierOffer"];
export type Request = Schemas["PurchaseRequest"];
export type RequestWrite = Schemas["PurchaseRequestWrite"];
export type ReceiptWrite = Schemas["ReceiptCreate"];
type OfferWrite = Omit<SupplierOffer, "id" | "supplier_name" | "part_name" | "part_article">;

type Lists = {
  "/procurement/deficit/": { results: Deficit[]; count: number };
  "/supplier-offers/": Schemas["PaginatedSupplierOfferList"];
  "/purchase-requests/": Schemas["PaginatedPurchaseRequestList"];
};

export function useProcurementList<Path extends keyof Lists>(
  path: Path,
  params?: ListQueryParams,
  enabled = true,
) {
  return useQuery({
    queryKey: keys.procurement.list(path, params),
    enabled,
    queryFn: async ({ signal }) =>
      (await apiClient.get<Lists[Path]>(path, { params: toSearchParams(params), signal })).data,
  });
}

export function useProcurementNeeds(part: number | undefined) {
  return useQuery({
    queryKey: keys.procurement.needs(part),
    enabled: Boolean(part),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Schemas["ProcurementNeed"][]>("/procurement/needs/", {
          params: { part },
          signal,
        })
      ).data,
  });
}

export function useOfferComparison(part?: number, quantity?: string) {
  return useQuery({
    queryKey: keys.procurement.offers(part, quantity),
    enabled: Boolean(part && quantity),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<Schemas["OfferComparison"][]>("/supplier-offers/compare/", {
          params: { part, quantity },
          signal,
        })
      ).data,
  });
}

export function useSaveOffer() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, data }: { id?: number; data: OfferWrite }) => {
      if (id) return (await apiClient.patch<SupplierOffer>(`/supplier-offers/${id}/`, data)).data;
      return (await apiClient.post<SupplierOffer>("/supplier-offers/", data)).data;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.procurement.all }),
  });
}

export function usePurchaseRequestMutation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (
      operation:
        | { action: "create"; payload: RequestWrite }
        | { action: "revise"; id: number; payload: Schemas["RequestRevision"] }
        | { action: "confirm"; id: number; revision: string }
        | { action: "cancel"; id: number; reason: string },
    ) => {
      if (operation.action === "create") {
        return (await apiClient.post<Request>("/purchase-requests/", operation.payload)).data;
      }
      const payload =
        operation.action === "revise"
          ? operation.payload
          : operation.action === "cancel"
            ? { reason: operation.reason }
            : { revision: operation.revision };
      return (
        await apiClient.post<Request>(
          `/purchase-requests/${operation.id}/${operation.action}/`,
          payload,
        )
      ).data;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.procurement.all }),
  });
}

export function useCreateReceipt() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, data }: { id: number; data: ReceiptWrite }) =>
      (await apiClient.post<Purchase>(`/purchase-requests/${id}/receipts/`, data)).data,
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: keys.procurement.all });
      await client.invalidateQueries({ queryKey: keys.purchases.all });
    },
  });
}
