import type { CaptureSource } from "./devices";

export type AssignedCamera = {
  deviceId: string;
  label: string;
};

export type CameraSettings = {
  webcam?: AssignedCamera;
  microscope?: AssignedCamera;
  thermal?: AssignedCamera;
  preferred: CaptureSource;
};

const STORAGE_KEY = "sc.camera.settings";

export const CAMERA_ROLES: CaptureSource[] = ["webcam", "microscope", "thermal"];

export function emptyCameraSettings(): CameraSettings {
  return { preferred: "webcam" };
}

export function readCameraSettings(): CameraSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return emptyCameraSettings();
    const parsed = JSON.parse(raw) as Partial<CameraSettings>;
    return {
      webcam: parsed.webcam,
      microscope: parsed.microscope,
      thermal: parsed.thermal,
      preferred: CAMERA_ROLES.includes(parsed.preferred as CaptureSource)
        ? (parsed.preferred as CaptureSource)
        : "webcam",
    };
  } catch {
    return emptyCameraSettings();
  }
}

export function saveCameraSettings(settings: CameraSettings) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
}

export function matchAssigned(
  cameras: { deviceId: string; label: string }[],
  assigned?: AssignedCamera,
) {
  if (!assigned) return undefined;
  return (
    cameras.find((camera) => camera.deviceId === assigned.deviceId) ??
    cameras.find((camera) => camera.label === assigned.label)
  );
}
