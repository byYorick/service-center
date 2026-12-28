export type ThermalReading = {
  available: boolean;
  center: number | null;
  max: number | null;
  maxX: number;
  maxY: number;
  cursor: number | null;
  width: number;
  height: number;
};

const EMPTY: ThermalReading = {
  available: false,
  center: null,
  max: null,
  maxX: 0,
  maxY: 0,
  cursor: null,
  width: 0,
  height: 0,
};

function plausible(value: number) {
  return Number.isFinite(value) && value > -40 && value < 550;
}

function celsiusFromRaw(raw: number) {
  return raw / 64 - 273.15;
}

function summarise(
  values: number[],
  width: number,
  height: number,
  cursor?: { x: number; y: number },
): ThermalReading {
  let max = values[0];
  let maxX = 0;
  let maxY = 0;
  values.forEach((value, index) => {
    if (value > max) {
      max = value;
      maxX = index % width;
      maxY = Math.floor(index / width);
    }
  });
  const cx = Math.floor(width / 2);
  const cy = Math.floor(height / 2);
  const cursorValue =
    cursor == null
      ? null
      : values[
          Math.min(height - 1, Math.max(0, cursor.y)) * width +
            Math.min(width - 1, Math.max(0, cursor.x))
        ];
  return {
    available: true,
    center: values[cy * width + cx],
    max,
    maxX,
    maxY,
    cursor: cursorValue ?? null,
    width,
    height,
  };
}

function decodePacked(bytes: Uint8Array, width: number, height: number): number[] | null {
  if (width !== 256 || height < 384) return null;
  if (bytes.length < width * height * 2) return null;
  const values: number[] = [];
  for (let i = 0; i < width * 192; i += 1) {
    const offset = (width * 192 + i) * 2;
    values.push(celsiusFromRaw(bytes[offset] | (bytes[offset + 1] << 8)));
  }
  return values.every(plausible) ? values : null;
}

async function frameBytes(video: HTMLVideoElement): Promise<{
  bytes: Uint8Array;
  width: number;
  height: number;
} | null> {
  if (typeof VideoFrame === "undefined" || video.videoWidth === 0) return null;
  const frame = new VideoFrame(video);
  try {
    if (frame.displayWidth !== 256 || frame.displayHeight < 384) return null;
    const size = frame.allocationSize();
    const bytes = new Uint8Array(size);
    await frame.copyTo(bytes);
    return { bytes, width: frame.displayWidth, height: frame.displayHeight };
  } catch {
    return null;
  } finally {
    frame.close();
  }
}

export function thermalPreviewSize(video: HTMLVideoElement) {
  const width = video.videoWidth || 256;
  const height = video.videoHeight || 192;
  if (height >= 384) return { width, height: 192 };
  if (height >= 196) return { width, height: 192 };
  return { width, height };
}

export async function readThermal(
  video: HTMLVideoElement,
  cursor?: { x: number; y: number },
): Promise<ThermalReading> {
  const packed = await frameBytes(video);
  if (packed) {
    const values = decodePacked(packed.bytes, packed.width, packed.height);
    if (values) return summarise(values, 256, 192, cursor);
  }
  const canvas = document.createElement("canvas");
  const preview = thermalPreviewSize(video);
  canvas.width = preview.width;
  canvas.height = preview.height;
  const context = canvas.getContext("2d");
  if (!context || video.videoWidth === 0) return EMPTY;
  context.drawImage(
    video,
    0,
    0,
    preview.width,
    preview.height,
    0,
    0,
    preview.width,
    preview.height,
  );
  return { ...EMPTY, width: preview.width, height: preview.height };
}

export function formatCelsius(value: number | null) {
  return value == null ? "—" : `${value.toFixed(1)} °C`;
}
