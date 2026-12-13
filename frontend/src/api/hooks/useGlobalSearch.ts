import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

export function useGlobalSearch(term: string) {
  return useQuery({
    queryKey: keys.globalSearch(term),
    enabled: term.length >= 2,
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<components["schemas"]["GlobalSearch"]>("/global-search/", {
          params: { q: term },
          signal,
        })
      ).data,
  });
}
