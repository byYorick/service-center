const storageKey = "intake-attempt-v1";

export type IntakeAttempt = {
  user: number;
  client: number;
  key: string;
};

// Только идентификаторы уже отправляемой операции, без содержимого формы.
export function storeAttempt(attempt: IntakeAttempt | null) {
  try {
    if (attempt) sessionStorage.setItem(storageKey, JSON.stringify(attempt));
    else sessionStorage.removeItem(storageKey);
    return true;
  } catch {
    return false;
  }
}

export function readAttempt(user?: number): IntakeAttempt | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (
      user &&
      value?.user === user &&
      Number.isSafeInteger(value.client) &&
      value.client > 0 &&
      typeof value.key === "string" &&
      /^[a-f0-9]{32}$/.test(value.key)
    )
      return value;
    if (value) storeAttempt(null);
  } catch {
    storeAttempt(null);
  }
  return null;
}
