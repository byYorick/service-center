import {
  cameraError,
  listCameras,
  openCamera,
  sourceLabel,
  type CameraDevice,
  type CaptureSource,
} from "./devices";
import { photoFromVideo, recorderMime, startRecording } from "./record";
import { matchAssigned, readCameraSettings } from "./settings";
import { readThermal } from "./thermal";

export type CheckStatus = "pass" | "fail" | "skip";

export type CameraCheck = {
  name: string;
  status: CheckStatus;
  detail: string;
};

function result(name: string, status: CheckStatus, detail: string): CameraCheck {
  return { name, status, detail };
}

async function waitForFrame(video: HTMLVideoElement) {
  if (video.videoWidth > 0) return;
  await new Promise<void>((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error("Камера не отдала кадр.")), 4000);
    const done = () => {
      if (video.videoWidth === 0) return;
      window.clearTimeout(timer);
      resolve();
    };
    video.onloadeddata = done;
    video.onplaying = done;
  });
  if (video.videoWidth === 0) throw new Error("Камера не отдала кадр.");
}

async function checkCamera(camera: CameraDevice): Promise<CameraCheck[]> {
  const title = `${sourceLabel(camera.source)} · ${camera.label}`;
  let stream: MediaStream | undefined;
  let recorded: MediaStream | undefined;
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  try {
    stream = await openCamera(camera.deviceId, camera.source);
    video.srcObject = stream;
    await video.play();
    await waitForFrame(video);
    const size = `${video.videoWidth}×${video.videoHeight}`;
    const photo = await photoFromVideo(
      video,
      camera.source === "thermal" ? Math.min(video.videoHeight, 192) : undefined,
    );
    const rows = [
      result(`${title}: кадр`, "pass", `Камера открылась, размер ${size}.`),
      result(
        `${title}: фото`,
        photo.size > 0 ? "pass" : "fail",
        photo.size > 0 ? "Снимок получен." : "Снимок пустой.",
      ),
    ];
    if (recorderMime() || typeof MediaRecorder !== "undefined") {
      recorded = stream.clone();
      const recording = startRecording(recorded);
      await new Promise((resolve) => window.setTimeout(resolve, 400));
      recording.recorder.stop();
      const clip = await recording.done;
      rows.push(
        result(
          `${title}: видео`,
          clip.size > 0 ? "pass" : "fail",
          clip.size > 0 ? "Короткий ролик записан." : "Ролик пустой.",
        ),
      );
    } else {
      rows.push(result(`${title}: видео`, "fail", "Браузер не записывает видео."));
    }
    if (camera.source === "thermal") {
      const reading = await readThermal(video);
      rows.push(
        result(
          `${title}: температура`,
          reading.available ? "pass" : "fail",
          reading.available
            ? `Центр ${reading.center?.toFixed(1)} °C, максимум ${reading.max?.toFixed(1)} °C.`
            : "Браузер не отдал сырой кадр, градусы недоступны.",
        ),
      );
    }
    return rows;
  } catch (error) {
    return [result(title, "fail", cameraError(error))];
  } finally {
    recorded?.getTracks().forEach((track) => track.stop());
    stream?.getTracks().forEach((track) => track.stop());
    video.srcObject = null;
  }
}

export async function runCameraChecks(): Promise<CameraCheck[]> {
  const rows: CameraCheck[] = [];
  rows.push(
    result(
      "Защищённое соединение",
      window.isSecureContext ? "pass" : "fail",
      window.isSecureContext
        ? "Камера доступна в этом окне."
        : "Откройте систему по HTTPS или на localhost.",
    ),
  );
  if (!navigator.mediaDevices?.getUserMedia) {
    rows.push(result("Доступ браузера", "fail", "Браузер не открывает камеру."));
    return rows;
  }
  rows.push(result("Доступ браузера", "pass", "Браузер умеет открывать камеру."));
  let cameras: CameraDevice[] = [];
  try {
    cameras = await listCameras();
    rows.push(
      result(
        "Разрешение",
        cameras.length ? "pass" : "fail",
        cameras.length ? `Найдено камер: ${cameras.length}.` : "Камеры не найдены.",
      ),
    );
  } catch (error) {
    rows.push(result("Разрешение", "fail", cameraError(error)));
    return rows;
  }
  const settings = readCameraSettings();
  for (const role of ["webcam", "microscope", "thermal"] as CaptureSource[]) {
    const assigned = matchAssigned(cameras, settings[role]);
    if (!settings[role]) {
      rows.push(result(sourceLabel(role), "skip", "Камера этой роли не назначена."));
      continue;
    }
    if (!assigned) {
      rows.push(result(sourceLabel(role), "fail", "Назначенная камера сейчас не подключена."));
      continue;
    }
    const camera = cameras.find((row) => row.deviceId === assigned.deviceId);
    if (camera) rows.push(...(await checkCamera({ ...camera, source: role })));
  }
  if (!settings.webcam && !settings.microscope && !settings.thermal) {
    for (const camera of cameras) rows.push(...(await checkCamera(camera)));
  }
  return rows;
}
