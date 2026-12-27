import Cropper, { DEFAULT_TEMPLATE } from "cropperjs";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  type PointerEvent,
  type RefObject,
  type WheelEvent,
} from "react";

import { canvasPoint, paintMarks, type Label, type Stroke } from "./photoMarks";
import { useMediaView } from "./useMediaView";

type Tool = "crop" | "pencil" | "text";

export function PhotoStage({
  url,
  tool,
  caption,
  source,
  strokes,
  labels,
  frame,
  bitmap,
  imageRef,
  canvasRef,
  view,
  onCropper,
  onStroke,
  onLabel,
}: {
  url: string;
  tool: Tool;
  caption: string;
  source?: string;
  strokes: Stroke[];
  labels: Label[];
  frame: { width: number; height: number };
  bitmap: RefObject<HTMLImageElement | null>;
  imageRef: RefObject<HTMLImageElement>;
  canvasRef: RefObject<HTMLCanvasElement>;
  view: ReturnType<typeof useMediaView>;
  onCropper: (instance: Cropper | null) => void;
  onStroke: (update: (current: Stroke[]) => Stroke[]) => void;
  onLabel: (label: Label) => void;
}) {
  const drawing = useRef(false);
  const cropPan = useRef<{ x: number; y: number } | null>(null);
  const cropper = useRef<Cropper | null>(null);
  const marking = tool !== "crop";

  useEffect(() => {
    if (marking) return;
    const image = imageRef.current;
    if (!image || !url) return;
    const instance = new Cropper(image, {
      template: DEFAULT_TEMPLATE.replace('initial-coverage="0.5"', 'initial-coverage="1"'),
    });
    const canvas = instance.getCropperCanvas();
    if (canvas) {
      canvas.style.width = "100%";
      canvas.style.height = `${frame.height}px`;
    }
    cropper.current = instance;
    onCropper(instance);
    return () => {
      instance.destroy();
      cropper.current = null;
      onCropper(null);
    };
  }, [frame.height, imageRef, marking, onCropper, url]);

  useLayoutEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !marking) return;
    const paint = (image: CanvasImageSource, width: number, height: number) =>
      paintMarks(canvas, image, width, height, strokes, labels);
    if (bitmap.current && !source) {
      paint(bitmap.current, bitmap.current.width, bitmap.current.height);
      return;
    }
    const image = new Image();
    image.onload = () => paint(image, image.width, image.height);
    image.src = source ?? url;
    if (image.complete && image.width > 0) paint(image, image.width, image.height);
  }, [bitmap, canvasRef, labels, marking, source, strokes, url]);

  function pointFrom(event: PointerEvent<HTMLCanvasElement>) {
    return canvasRef.current ? canvasPoint(canvasRef.current, event.clientX, event.clientY) : null;
  }

  function onWheel(event: WheelEvent<HTMLDivElement>) {
    event.preventDefault();
    if (marking) view.onWheel(event);
    else cropper.current?.getCropperImage()?.$zoom(event.deltaY < 0 ? 0.1 : -0.1);
  }

  return (
    <div
      style={{
        width: frame.width,
        height: frame.height,
        maxWidth: "100%",
        overflow: "hidden",
        touchAction: "none",
        background: "#111",
      }}
      onWheel={onWheel}
      onPointerDown={(event) => {
        if (event.button !== 1) return;
        event.preventDefault();
        if (marking) view.onPointerDown(event);
        else {
          try {
            event.currentTarget.setPointerCapture(event.pointerId);
          } catch {
            /* the pan still works from later pointer events */
          }
          cropPan.current = { x: event.clientX, y: event.clientY };
        }
      }}
      onPointerMove={(event) => {
        if (marking) {
          view.onPointerMove(event);
          return;
        }
        if (!cropPan.current) return;
        cropper.current
          ?.getCropperImage()
          ?.$move(event.clientX - cropPan.current.x, event.clientY - cropPan.current.y);
        cropPan.current = { x: event.clientX, y: event.clientY };
      }}
      onPointerUp={() => {
        cropPan.current = null;
        view.onPointerUp();
      }}
      onAuxClick={(event) => event.preventDefault()}
    >
      {marking ? (
        <canvas
          ref={canvasRef}
          style={{
            width: "100%",
            height: "100%",
            objectFit: "contain",
            touchAction: "none",
            cursor: "crosshair",
            transform: `translate(${view.offset.x}px, ${view.offset.y}px) scale(${view.scale})`,
            transformOrigin: "center center",
          }}
          onPointerDown={(event) => {
            if (event.button !== 0) return;
            const point = pointFrom(event);
            if (!point) return;
            if (tool === "text") {
              if (!caption.trim()) return;
              onLabel({ ...point, text: caption.trim() });
              return;
            }
            drawing.current = true;
            event.currentTarget.setPointerCapture(event.pointerId);
            onStroke((current) => [...current, [point]]);
          }}
          onPointerMove={(event) => {
            if (!drawing.current || tool !== "pencil") return;
            const point = pointFrom(event);
            if (!point) return;
            onStroke((current) => {
              const next = current.slice();
              const last = next.at(-1);
              if (!last) return current;
              next[next.length - 1] = [...last, point];
              return next;
            });
          }}
          onPointerUp={() => {
            drawing.current = false;
          }}
        />
      ) : url ? (
        <img ref={imageRef} src={url} alt="Кадр для правки" style={{ maxWidth: "100%" }} />
      ) : null}
    </div>
  );
}
