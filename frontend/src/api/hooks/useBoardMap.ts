import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type BoardPhoto = Schemas["BoardPhoto"];
export type BoardMarker = Schemas["BoardMarker"];
export type BoardMarkerWrite = Schemas["BoardMarkerWrite"];
export type BoardPhotoWrite = Omit<Schemas["BoardPhotoWrite"], "file"> & { file: File };
const base = (board: number) => `/board-revisions/${board}/photos/`;

export function useBoardPhotos(board: number) {
  return useQuery({
    queryKey: keys.boardMap.photos(board),
    queryFn: async ({ signal }) =>
      (await apiClient.get<BoardPhoto[]>(base(board), { signal })).data,
  });
}

export function useBoardImage(board: number, image: number) {
  return useQuery({
    queryKey: keys.boardMap.image(board, image),
    queryFn: async ({ signal }) =>
      (await apiClient.get<Blob>(`${base(board)}${image}/`, { signal, responseType: "blob" })).data,
  });
}

export function useBoardMarkers(board: number, image: number) {
  return useQuery({
    queryKey: keys.boardMap.markers(board, image),
    queryFn: async ({ signal }) =>
      (await apiClient.get<BoardMarker[]>(`${base(board)}${image}/markers/`, { signal })).data,
  });
}

export function useBoardPhotoUpload(board: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (data: BoardPhotoWrite) => {
      const form = new FormData();
      form.set("file", data.file);
      form.set("source", data.source);
      form.set("confirmed", String(data.confirmed));
      return (await apiClient.post<BoardPhoto>(base(board), form)).data;
    },
    onSuccess: () => client.invalidateQueries({ queryKey: keys.boardMap.photos(board) }),
  });
}

export function useBoardMarkerCreate(board: number, image: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (data: BoardMarkerWrite) => apiClient.post(`${base(board)}${image}/markers/`, data),
    onSuccess: () => client.invalidateQueries({ queryKey: keys.boardMap.markers(board, image) }),
  });
}
