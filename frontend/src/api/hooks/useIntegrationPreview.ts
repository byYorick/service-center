import { useMutation } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";

type Schemas = components["schemas"];
export type OfferFeedCandidate = Schemas["OfferFeedCandidate"];

export function useMarkingRecognition() {
  return useMutation({
    mutationFn: async (file: File) => {
      const data = new FormData();
      data.set("file", file);
      return (await apiClient.post<Schemas["MarkingRecognition"]>("/marking-recognition/", data))
        .data;
    },
  });
}

export function useOfferFeedPreview() {
  return useMutation({
    mutationFn: async ({ file, supplier }: { file: File; supplier: number }) => {
      const data = new FormData();
      data.set("file", file);
      data.set("supplier", String(supplier));
      return (
        await apiClient.post<Schemas["OfferFeedRow"][]>("/supplier-offer-feeds/preview/", data)
      ).data;
    },
  });
}
