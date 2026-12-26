import { useQuery } from "@tanstack/react-query";
import { apiClient } from "../client";
import { keys } from "../keys";
import type { components } from "../generated/schema";

type Schema = components["schemas"];
type Sources = {
  diagnostics: Schema["DiagnosticRevision"];
  approvals: Schema["Approval"];
  "estimate-changes": Schema["EstimateChange"];
  attachments: Schema["OrderAttachment"];
  quality: Schema["QualityProtocol"];
};

// Только при открытии хронологии. Каждый источник обновляется и повторяется независимо.
export function useTimelineRows<T extends keyof Sources>(id: number, section: T) {
  return useQuery({
    queryKey: keys.orders.timeline(id, section),
    queryFn: async ({ signal }) => {
      const rows: Sources[T][] = [];
      for (let page = 1; ; page++) {
        const { data } = await apiClient.get<{ results: Sources[T][]; next: string | null }>(
          `/orders/${id}/${section}/`,
          { params: { page, page_size: 100 }, signal },
        );
        rows.push(...data.results);
        if (!data.next) return rows;
      }
    },
  });
}
