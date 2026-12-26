import { useRef } from "react";
import { apiClient, newReplayKey } from "../client";

/**
 * Если потеряны оба ответа (запрос и автоматический повтор), ручное подтверждение
 * той же формы должно получить результат первой операции. Храним только в памяти
 * текущей формы. После подтверждения даже одинаковые платежи являются разными.
 */
export function useReplayablePost() {
  return useReplayableWrite("post");
}

export function useReplayableWrite(method: "put" | "post") {
  const pending = useRef<{ signature: string; key: string } | null>(null);
  return async function post<Result>(path: string, payload: unknown) {
    const signature = JSON.stringify([path, payload]);
    if (pending.current?.signature !== signature) {
      pending.current = { signature, key: newReplayKey() };
    }
    const attempt = pending.current;
    const response = await apiClient[method]<Result>(path, payload, {
      headers: { "Idempotency-Key": attempt.key },
    });
    if (pending.current === attempt) pending.current = null;
    return response;
  };
}
