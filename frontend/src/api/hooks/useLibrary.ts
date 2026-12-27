import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type DocumentRow = Schemas["Library"];

export function useLibrary(params: {
  q: string;
  model: number | null;
  kind?: string;
  page: number;
  local: boolean;
}) {
  return useQuery({
    queryKey: keys.library.list(params),
    queryFn: async ({ signal }) =>
      (await apiClient.get<Schemas["PaginatedLibraryList"]>("/library/", { params, signal })).data,
  });
}

export function useImportLibrary() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (data: FormData) =>
      (await apiClient.post<Schemas["LibraryResult"]>("/library/import/", data)).data,
    onSuccess: () => client.invalidateQueries({ queryKey: keys.library.all }),
  });
}

export async function libraryBlob(document: DocumentRow) {
  const response = await apiClient.get<Blob>(`/library/${document.id}/file/`, {
    responseType: "blob",
  });
  return URL.createObjectURL(response.data);
}
