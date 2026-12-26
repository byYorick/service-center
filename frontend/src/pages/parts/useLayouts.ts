import { keys } from "@/api/keys";
import { useQuery } from "@tanstack/react-query";
import type { components } from "@/api/generated/schema";
import { apiClient } from "@/api/client";
import { usePartCategories } from "@/api/hooks/usePartCategories";
import { lineage } from "./categoryPath";
type Layout = components["schemas"]["SharedLayout"];
export function useLayouts() {
  const categories = usePartCategories({ page_size: 200 });
  const query = useQuery({
    queryKey: keys.printing.layouts,
    queryFn: async () => (await apiClient.get<Layout[]>("/labels/layouts/")).data,
  });
  function find(
    category: number | null | undefined,
    media: Layout["media"],
    purpose: Layout["purpose"],
  ) {
    for (const node of lineage(categories.data?.results ?? [], category)) {
      const match = query.data?.find(
        (x) => x.category === node.id && x.media === media && x.purpose === purpose,
      );
      if (match) return match;
    }
  }
  return { find, categories, query };
}
