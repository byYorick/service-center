import { useMutation } from "@tanstack/react-query";
import { PERM_ADD_REPAIR_ORDER } from "@/shared/permissions";
import { readDraft, removeDraft } from "@/shared/intakeDraft";
import { fetchMe } from "./useAuth";
import { fetchClientDevices } from "./useDevices";
import { fetchTechnicians } from "./useOrders";
import { apiClient } from "../client";
import type { Client } from "../types";

export function useRestoreIntake(user: number) {
  return useMutation({
    mutationFn: async () => {
      const me = await fetchMe();
      if (me.id !== user || !me.is_active || !me.permissions.includes(PERM_ADD_REPAIR_ORDER)) {
        removeDraft();
        throw new Error("Права изменились. Обновите страницу.");
      }
      const { values } = readDraft(user);
      if (!values) throw new Error("Черновик больше недоступен. Начните новую приёмку.");
      const { client, items } = values;
      const [person, devices, technicians] = await Promise.all([
        client ? apiClient.get<Client>(`/clients/${client}/`) : null,
        client ? fetchClientDevices(client, { page_size: 200, is_active: true }, true) : null,
        fetchTechnicians(),
      ]);
      if (client && (!person?.data.is_active || person.data.id !== client))
        throw new Error("Клиент больше не активен. Проверьте карточку клиента.");
      const active = new Set(
        devices?.results.filter((d) => d.is_active && d.client_id === client).map((d) => d.id),
      );
      const staff = new Set(technicians.map((t) => t.id));
      const warnings: string[] = [];
      for (const row of items) {
        if (row.device && !active.has(row.device)) {
          row.device = undefined;
          warnings.push("Выберите заново недоступное оборудование.");
        }
      }
      for (const terms of [values, ...items.map((row) => row.terms)]) {
        if (terms?.technician && !staff.has(terms.technician)) {
          terms.technician = null;
          warnings.push("Недоступный мастер снят. Проверьте назначения.");
        }
      }
      return { values, warning: [...new Set(warnings)].join(" ") };
    },
  });
}
