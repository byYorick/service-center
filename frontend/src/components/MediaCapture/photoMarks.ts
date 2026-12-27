export type Point = { x: number; y: number };
export type Stroke = Point[];
export type Label = { x: number; y: number; text: string };

export function paintMarks(
  canvas: HTMLCanvasElement,
  image: CanvasImageSource,
  width: number,
  height: number,
  strokes: Stroke[],
  labels: Label[],
) {
  const context = canvas.getContext("2d");
  if (!context) return;
  canvas.width = width;
  canvas.height = height;
  context.drawImage(image, 0, 0);
  context.lineCap = "round";
  context.lineJoin = "round";
  context.strokeStyle = "rgba(212, 56, 13, 0.85)";
  context.lineWidth = Math.max(4, canvas.width / 120);
  for (const stroke of strokes) {
    if (stroke.length < 2) continue;
    context.beginPath();
    context.moveTo(stroke[0].x, stroke[0].y);
    for (const point of stroke.slice(1)) context.lineTo(point.x, point.y);
    context.stroke();
  }
  context.fillStyle = "#fff";
  context.strokeStyle = "#111";
  context.lineWidth = 3;
  context.font = `${Math.max(18, canvas.width / 24)}px sans-serif`;
  for (const label of labels) {
    context.strokeText(label.text, label.x, label.y);
    context.fillText(label.text, label.x, label.y);
  }
}

export function canvasPoint(canvas: HTMLCanvasElement, clientX: number, clientY: number): Point {
  const box = canvas.getBoundingClientRect();
  return {
    x: ((clientX - box.left) / box.width) * canvas.width,
    y: ((clientY - box.top) / box.height) * canvas.height,
  };
}

export function imageToJpegUrl(image: CanvasImageSource, width: number, height: number) {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  canvas.getContext("2d")?.drawImage(image, 0, 0);
  return canvas.toDataURL("image/jpeg", 0.92);
}

export async function flattenCrop(
  cropped: HTMLCanvasElement | null,
  original: HTMLImageElement | null,
  fallback: string,
) {
  const usable =
    cropped &&
    cropped.width >= 120 &&
    cropped.height >= 120 &&
    (!original || cropped.width * cropped.height >= original.width * original.height * 0.05);
  if (usable && cropped) return imageToJpegUrl(cropped, cropped.width, cropped.height);
  if (original) return imageToJpegUrl(original, original.width, original.height);
  return fallback;
}

export async function canvasFromUrl(url: string) {
  const image = new Image();
  image.src = url;
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = image.width;
  canvas.height = image.height;
  canvas.getContext("2d")?.drawImage(image, 0, 0);
  return canvas;
}
