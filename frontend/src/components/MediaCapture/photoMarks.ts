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

export function canvasPoint(
  canvas: HTMLCanvasElement,
  clientX: number,
  clientY: number,
): Point | null {
  const box = canvas.getBoundingClientRect();
  const scale = Math.min(box.width / canvas.width, box.height / canvas.height);
  if (!scale) return null;
  const x = (clientX - box.left - box.width / 2) / scale + canvas.width / 2;
  const y = (clientY - box.top - box.height / 2) / scale + canvas.height / 2;
  return x < 0 || y < 0 || x >= canvas.width || y >= canvas.height ? null : { x, y };
}

export function imageToJpegUrl(canvas: HTMLCanvasElement) {
  return canvas.toDataURL("image/jpeg", 0.92);
}
