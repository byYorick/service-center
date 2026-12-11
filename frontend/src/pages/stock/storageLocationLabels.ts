import type { StorageLocation } from "@/api/hooks/useStorageLocations";

export const LOCATION_NAMES: Record<StorageLocation["kind"], string> = {
  cabinet: "Шкаф",
  shelf: "Полка",
  bin: "Кассетница",
  cell: "Ячейка",
  unplaced: "Без размещения",
  quarantine: "Карантин",
  repair: "Зона ремонта",
};

export const LOCATION_CONTAINER_KINDS: StorageLocation["kind"][] = ["cabinet", "shelf", "bin"];
export const LOCATION_STORAGE_KINDS: StorageLocation["kind"][] = ["cell", "unplaced", "quarantine"];
