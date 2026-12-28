import { useRef, useState, type PointerEvent, type WheelEvent } from "react";

const MIN_SCALE = 0.5;
const MAX_SCALE = 8;

export function useMediaView() {
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const pan = useRef<{ x: number; y: number; ox: number; oy: number } | null>(null);

  function zoomBy(delta: number) {
    setScale((current) => Math.min(MAX_SCALE, Math.max(MIN_SCALE, current + delta)));
  }

  function reset() {
    setScale(1);
    setOffset({ x: 0, y: 0 });
  }

  function onWheel(event: WheelEvent<HTMLElement>) {
    event.preventDefault();
    zoomBy(event.deltaY < 0 ? 0.15 : -0.15);
  }

  function onPointerDown(event: PointerEvent<HTMLElement>) {
    if (event.button !== 1) return false;
    event.preventDefault();
    try {
      event.currentTarget.setPointerCapture(event.pointerId);
    } catch {
      /* the pan still works from later pointer events */
    }
    pan.current = { x: event.clientX, y: event.clientY, ox: offset.x, oy: offset.y };
    return true;
  }

  function onPointerMove(event: PointerEvent<HTMLElement>) {
    if (!pan.current) return false;
    setOffset({
      x: pan.current.ox + event.clientX - pan.current.x,
      y: pan.current.oy + event.clientY - pan.current.y,
    });
    return true;
  }

  function onPointerUp() {
    pan.current = null;
  }

  return {
    scale,
    offset,
    zoomIn: () => zoomBy(0.25),
    zoomOut: () => zoomBy(-0.25),
    reset,
    onWheel,
    onPointerDown,
    onPointerMove,
    onPointerUp,
    panning: () => Boolean(pan.current),
  };
}

export function fitFrame(
  width: number,
  height: number,
  options?: { minSide?: number; maxWidth?: number; maxHeight?: number },
) {
  const maxWidth = options?.maxWidth ?? Math.max(280, window.innerWidth - 80);
  const maxHeight = options?.maxHeight ?? Math.max(200, Math.round(window.innerHeight * 0.7));
  const fit = Math.min(maxWidth / width, maxHeight / height);
  const minSide = options?.minSide ?? 0;
  const grow = minSide > 0 ? minSide / Math.min(width, height) : 1;
  const scale = Math.min(fit, Math.max(grow, Math.min(1, fit)));
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}
