import { useLocation } from "react-router-dom";
import { useLayoutEffect } from "react";
export function useRestoreOrders(ready: boolean) {
  const { state, key } = useLocation();
  useLayoutEffect(() => {
    if (!ready || !Number.isFinite(state?.top)) return;
    window.scrollTo(0, state.top);
    const board = document.getElementById("orders-board");
    if (board && Number.isFinite(state.left)) board.scrollLeft = state.left;
  }, [key, ready, state]);
}
