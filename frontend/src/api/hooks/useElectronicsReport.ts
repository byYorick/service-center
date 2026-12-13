import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

export function useElectronicsReport(period: {
  date_from?: string;
  date_to?: string;
  page?: number;
  page_size?: number;
}) {
  return useQuery({
    queryKey: keys.reports.detail("electronics", period),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<components["schemas"]["ElectronicsReport"]>("/reports/electronics/", {
          signal,
          params: period,
        })
      ).data,
  });
}
