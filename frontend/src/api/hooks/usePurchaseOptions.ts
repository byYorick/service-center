import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";
import { toSearchParams, type ListQueryParams } from "../listParams";
import type { Supplier } from "../types";

export type PurchaseOption = components["schemas"]["PurchaseOption"];
export function usePurchaseOptions(filters: ListQueryParams, enabled = true) {
  const params = toSearchParams(filters);
  return useQuery({
    queryKey: keys.parts.purchaseOptions(params),
    enabled,
    staleTime: 0,
    retry: false,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<components["schemas"]["PaginatedPurchaseOptionList"]>(
          "/parts/purchase-options/",
          { params, signal },
        )
      ).data,
  });
}

export function usePurchaseSupplier(id: number) {
  return useQuery({
    queryKey: keys.suppliers.detail(id),
    queryFn: async ({ signal }) =>
      (await apiClient.get<Supplier>("/suppliers/" + id + "/", { signal })).data,
  });
}

export function useLinkVendorCode(id: number, supplier: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (code: string) =>
      apiClient.post("/parts/" + id + "/vendor-codes/", {
        supplier_id: supplier,
        vendor_sku: code,
      }),
    onSuccess: async () => {
      await Promise.all(
        [keys.parts.all, keys.partOptions].map((queryKey) =>
          client.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
}
