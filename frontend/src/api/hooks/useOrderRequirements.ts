import { useReplayablePost } from "./useReplayablePost";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../client";
import type { components } from "../generated/schema";
import { keys } from "../keys";

type Schemas = components["schemas"];
export type Requirement = Schemas["Requirement"];
export type Reservation = Schemas["StockReservation"];
export type RequirementWrite = Schemas["RequirementWrite"];
export type QuickConsume = Schemas["QuickConsume"];
export type ReservationAction = Schemas["ReservationAction"];
export type ReservationOperation = "issue" | "use" | "release" | "return" | "scrap" | "quarantine";

function requirementsPath(orderId: number) {
  return `/orders/${orderId}/part-requirements/`;
}

export function useOrderRequirements(orderId: number) {
  return useQuery({
    queryKey: keys.orders.requirements(orderId),
    refetchOnWindowFocus: true,
    queryFn: async ({ signal }) =>
      (await apiClient.get<Requirement[]>(requirementsPath(orderId), { signal })).data,
  });
}

export function useRequirementMutation(orderId: number) {
  const post = useReplayablePost();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (
      request:
        | { action: "create"; payload: RequirementWrite }
        | { action: "cancel"; requirement: number }
        | { action: "reserve" | "reserve-and-use"; requirement: number; payload: QuickConsume }
        | {
            action: "reservation";
            requirement: number;
            reservation: number;
            operation: ReservationOperation;
            payload: ReservationAction;
          },
    ) => {
      const root = requirementsPath(orderId);
      if (request.action === "create") {
        await post(root, request.payload);
      } else if (request.action === "cancel") {
        await post(`${root}${request.requirement}/cancel/`, {});
      } else if (request.action === "reservation") {
        const target = `${root}${request.requirement}/reservations/${request.reservation}/`;
        await post(`${target}${request.operation}/`, request.payload);
      } else {
        await post(`${root}${request.requirement}/${request.action}/`, request.payload);
      }
    },
    onSettled: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.orders.all }),
        client.invalidateQueries({ queryKey: keys.stock.all }),
        client.invalidateQueries({ queryKey: keys.lots.all }),
        client.invalidateQueries({ queryKey: keys.parts.all }),
        client.invalidateQueries({ queryKey: keys.storageLocations.all }),
        client.invalidateQueries({ queryKey: keys.procurement.all }),
      ]);
    },
  });
}
