import type { PartCategory } from "@/api/types";
export function lineage(categories: PartCategory[], id?: number | null) {
  const result: PartCategory[] = [];
  let node = categories.find((c) => c.id === id);
  while (node && !result.includes(node)) {
    result.push(node);
    const parent = node.parent_id;
    node = categories.find((c) => c.id === parent);
  }
  return result;
}
export function categoryPath(categories: PartCategory[], id: number) {
  return lineage(categories, id)
    .reverse()
    .map((c) => c.name)
    .join(" / ");
}
