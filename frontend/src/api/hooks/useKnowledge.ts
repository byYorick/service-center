import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type CaseDraft = Schemas["CaseDraft"];
export type CaseRevision = Schemas["CaseRevision"];
export type CaseFile = Schemas["CaseFile"];
export type CaseFileWrite = Omit<Schemas["CaseFileWrite"], "file"> & { file: File };
type Action = Schemas["CaseRevisionAction"];

const base = (id: number) => `/repair-cases/${id}/revisions/`;

export function useCaseHistory(id: number, page: number) {
  return useQuery({
    queryKey: keys.quality.caseHistory(id, page),
    queryFn: async ({ signal }) =>
      (
        await apiClient.get<{ results: CaseRevision[]; count: number }>(base(id), {
          params: { page },
          signal,
        })
      ).data,
  });
}

export function useCaseEditor(id: number) {
  const create = useReplayablePost();
  const action = useReplayablePost();
  const client = useQueryClient();
  const refresh = () => client.invalidateQueries({ queryKey: keys.quality.cases });
  return {
    create: useMutation({
      mutationFn: (data: CaseDraft) => create(base(id), data),
      onSuccess: refresh,
    }),
    action: useMutation({
      mutationFn: ({ revision, ...data }: Action & { revision: number }) =>
        action(`${base(id)}${revision}/state/`, data),
      onSuccess: refresh,
    }),
    upload: useMutation({
      mutationFn: async (data: CaseFileWrite & { revision: number }) => {
        const payload = new FormData();
        payload.set("file", data.file);
        payload.set("kind", data.kind);
        payload.set("source", data.source);
        payload.set("compatibility", data.compatibility);
        payload.set("rights_confirmed", String(data.rights_confirmed));
        if (data.expected_sha256) payload.set("expected_sha256", data.expected_sha256);
        await apiClient.post(`${base(id)}${data.revision}/files/`, payload);
      },
      onSuccess: refresh,
    }),
  };
}

export async function downloadCaseFile(id: number, revision: number, file: CaseFile) {
  const { data } = await apiClient.get<Blob>(`${base(id)}${revision}/files/${file.id}/download/`, {
    responseType: "blob",
  });
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = file.filename;
  a.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
