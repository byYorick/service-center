import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";

export type HealthResponse = {
  status: string;
  database: boolean;
};

export function useHealth() {
  return useQuery({
    queryKey: keys.health,
    queryFn: async (): Promise<HealthResponse> => {
      const { data } = await apiClient.get<HealthResponse>("/health/");
      return data;
    },
  });
}
