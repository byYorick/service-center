import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import type { CompanySettings, CompanySettingsUpdate } from "../types";

export function useCompanySettings() {
  return useQuery({
    queryKey: keys.companySettings.all,
    queryFn: async (): Promise<CompanySettings> => {
      const { data } = await apiClient.get<CompanySettings>("/company-settings/");
      return data;
    },
  });
}

export function useUpdateCompanySettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: CompanySettingsUpdate) => {
      const { data } = await apiClient.patch<CompanySettings>("/company-settings/", payload);
      return data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: keys.companySettings.all });
    },
  });
}
