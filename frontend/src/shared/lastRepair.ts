type LastRepair = {
  user: number;
  id: number;
  technician: number | null;
  tab: string;
  stage?: string;
};
const key = "lastRepair";
export function rememberRepair(value: LastRepair | null) {
  try {
    if (value) sessionStorage.setItem(key, JSON.stringify(value));
    else sessionStorage.removeItem(key);
  } catch {
    /* Без хранилища карточка остаётся доступной. */
  }
}
export function lastRepair(user: number): LastRepair | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(key) ?? "null");
    if (
      value?.user === user &&
      Number.isSafeInteger(value.id) &&
      value.id > 0 &&
      /^[a-z_]+$/.test(value.tab)
    )
      return value;
  } catch {
    return null;
  }
  return null;
}
