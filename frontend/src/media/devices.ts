import { matchAssigned, readCameraSettings } from "./settings";

export type CaptureSource = "webcam" | "microscope" | "thermal";

export type CameraDevice = {
  deviceId: string;
  label: string;
  source: CaptureSource;
};

const STORAGE_KEY = "sc.camera.deviceId";

export function classifyCamera(label: string): CaptureSource {
  const value = label.toLowerCase();
  if (
    ["t2", "xinfrared", "infiray", "xtherm", "thermal", "тепловиз"].some((token) =>
      value.includes(token),
    )
  )
    return "thermal";
  if (
    ["micro", "scope", "эндоскоп", "микроскоп", "uvc camera"].some((token) => value.includes(token))
  )
    return "microscope";
  return "webcam";
}

export function sourceLabel(source: CaptureSource): string {
  if (source === "thermal") return "Тепловизор";
  if (source === "microscope") return "USB-микроскоп";
  return "Веб-камера";
}

export function rememberedCamera(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    return null;
  }
}

export function rememberCamera(deviceId: string) {
  try {
    localStorage.setItem(STORAGE_KEY, deviceId);
  } catch {
    /* last camera is optional */
  }
}

export async function listCameras(): Promise<CameraDevice[]> {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error("Браузер не открывает камеру.");
  const probe = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
  probe.getTracks().forEach((track) => track.stop());
  const devices = await navigator.mediaDevices.enumerateDevices();
  const cameras = devices
    .filter((device) => device.kind === "videoinput")
    .map((device, index) => ({
      deviceId: device.deviceId,
      label: device.label || `Камера ${index + 1}`,
      source: classifyCamera(device.label),
    }));
  const settings = readCameraSettings();
  return cameras.map((camera) => {
    const assigned = CAMERA_ASSIGNMENTS.find((role) => {
      const match = matchAssigned(cameras, settings[role]);
      return match?.deviceId === camera.deviceId;
    });
    return assigned ? { ...camera, source: assigned } : camera;
  });
}

const CAMERA_ASSIGNMENTS: CaptureSource[] = ["webcam", "microscope", "thermal"];

export function preferredCamera(cameras: CameraDevice[]): CameraDevice | undefined {
  const settings = readCameraSettings();
  const assigned = matchAssigned(cameras, settings[settings.preferred]);
  if (assigned) return cameras.find((camera) => camera.deviceId === assigned.deviceId);
  const remembered = rememberedCamera();
  return cameras.find((camera) => camera.deviceId === remembered) ?? cameras[0];
}

export async function openCamera(deviceId: string, source: CaptureSource): Promise<MediaStream> {
  const video: MediaTrackConstraints = {
    deviceId: { exact: deviceId },
    width: source === "thermal" ? { ideal: 256 } : { ideal: 1280 },
    height: source === "thermal" ? { ideal: 196 } : { ideal: 720 },
  };
  return navigator.mediaDevices.getUserMedia({ video, audio: false });
}

export function cameraError(error: unknown): string {
  if (error instanceof DOMException && error.name === "NotAllowedError")
    return "Разрешите доступ к камере в браузере.";
  if (error instanceof DOMException && error.name === "NotFoundError")
    return "Камера не найдена. Подключите устройство или выберите файл.";
  if (!window.isSecureContext) return "Камера доступна по HTTPS или на localhost.";
  return error instanceof Error ? error.message : "Не удалось открыть камеру.";
}
