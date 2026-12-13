import { useMutation } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { ScanResult } from "../types";

/** Разбор штрихкода для перехода / заполнения поля (GET /scan/{code}). */
export function useScanLookup() {
  return useMutation({
    mutationFn: async (code: string) => {
      const trimmed = code.trim();
      const { data } = await apiClient.get<ScanResult>(`/scan/${encodeURIComponent(trimmed)}/`);
      return data;
    },
  });
}
