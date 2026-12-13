import { useMutation } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";

export type BasketRequest = components["schemas"]["BasketRequest"];
export type BasketQuote = components["schemas"]["BasketQuote"];

export function useBasketComparison() {
  return useMutation({
    mutationFn: async (basket: BasketRequest) =>
      (await apiClient.post<BasketQuote[]>("/supplier-offers/compare-baskets/", basket)).data,
  });
}
