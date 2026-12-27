import { Alert, Button, Modal, Select, Space, Typography } from "antd";
import { useEffect, useRef, useState } from "react";
import {
  cameraError,
  listCameras,
  openCamera,
  preferredCamera,
  rememberCamera,
  sourceLabel,
  type CameraDevice,
  type CaptureSource,
} from "@/media/devices";
import {
  PHOTO_LIMIT,
  VIDEO_LIMIT,
  VIDEO_LIMIT_MS,
  photoFromVideo,
  stampName,
  startRecording,
  videoDuration,
} from "@/media/record";
import {
  formatCelsius,
  readThermal,
  thermalPreviewSize,
  type ThermalReading,
} from "@/media/thermal";
import { PhotoEditor } from "./PhotoEditor";
import { VideoEditor } from "./VideoEditor";

export type CapturedMedia = { file: File; source: CaptureSource | "" };

export function MediaCapture({
  mode,
  close,
  save,
}: {
  mode: "photo" | "video";
  close: () => void;
  save: (media: CapturedMedia) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorder = useRef<ReturnType<typeof startRecording> | null>(null);
  const [cameras, setCameras] = useState<CameraDevice[]>([]);
  const [deviceId, setDeviceId] = useState<string>();
  const [error, setError] = useState<string>();
  const [recording, setRecording] = useState(false);
  const [draft, setDraft] = useState<Blob>();
  const [frame, setFrame] = useState<{ width: number; height: number }>();
  const [thermal, setThermal] = useState<ThermalReading>();
  const [cursor, setCursor] = useState<{ x: number; y: number }>();
  const camera = cameras.find((row) => row.deviceId === deviceId);

  useEffect(() => {
    let cancelled = false;
    listCameras()
      .then((rows) => {
        if (cancelled) return;
        setCameras(rows);
        setDeviceId(preferredCamera(rows)?.deviceId);
      })
      .catch((reason: unknown) => setError(cameraError(reason)));
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!deviceId || !camera || draft) return;
    let active = true;
    openCamera(deviceId, camera.source)
      .then((stream) => {
        if (!active) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          void videoRef.current.play();
        }
        rememberCamera(deviceId);
      })
      .catch((reason: unknown) => setError(cameraError(reason)));
    return () => {
      active = false;
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    };
  }, [camera, deviceId, draft]);

  useEffect(() => {
    if (camera?.source !== "thermal") return;
    const timer = window.setInterval(() => {
      const video = videoRef.current;
      if (video) void readThermal(video, cursor).then(setThermal);
    }, 400);
    return () => window.clearInterval(timer);
  }, [camera?.source, cursor]);

  async function takePhoto() {
    const video = videoRef.current;
    if (!video) return;
    const crop = camera?.source === "thermal" ? thermalPreviewSize(video).height : undefined;
    const blob = await photoFromVideo(video, crop);
    if (blob.size > PHOTO_LIMIT) {
      setError("Снимок больше 10 МиБ.");
      return;
    }
    setDraft(blob);
  }

  async function toggleRecord() {
    if (recorder.current) {
      if (recorder.current.recorder.state === "recording") recorder.current.recorder.stop();
      return;
    }
    if (!streamRef.current) return;
    setError(undefined);
    try {
      const session = startRecording(streamRef.current);
      recorder.current = session;
      setRecording(true);
      const timer = window.setTimeout(() => {
        if (session.recorder.state === "recording") session.recorder.stop();
      }, VIDEO_LIMIT_MS);
      const blob = await session.done.finally(() => window.clearTimeout(timer));
      if (!blob.size) setError("Камера не записала видео.");
      else if (blob.size > VIDEO_LIMIT) setError("Видео больше 40 МиБ.");
      else setDraft(blob);
    } catch {
      setError("Не удалось записать видео. Проверьте камеру.");
    } finally {
      recorder.current = null;
      setRecording(false);
    }
  }

  function finish(blob: Blob) {
    const extension = blob.type.includes("mp4")
      ? "mp4"
      : blob.type.startsWith("video/")
        ? "webm"
        : "jpg";
    const file = new File([blob], stampName(camera?.source ?? "file", extension), {
      type: blob.type,
    });
    save({ file, source: camera?.source ?? "" });
  }

  return (
    <Modal
      title={mode === "photo" ? "Снять фото" : "Записать видео"}
      open
      footer={null}
      onCancel={close}
      width={
        draft && mode === "photo" && frame
          ? Math.min(Math.max(frame.width + 48, 560), window.innerWidth - 24)
          : 720
      }
    >
      {error && <Alert type="error" message={error} style={{ marginBottom: 12 }} />}
      {draft ? (
        mode === "photo" ? (
          <PhotoEditor
            blob={draft}
            onCancel={() => {
              setDraft(undefined);
              setFrame(undefined);
            }}
            onSave={finish}
            onFrame={setFrame}
          />
        ) : (
          <VideoEditor blob={draft} onCancel={() => setDraft(undefined)} onSave={finish} />
        )
      ) : (
        <Space direction="vertical" style={{ width: "100%" }}>
          <Select
            disabled={recording}
            value={deviceId}
            options={cameras.map((row) => ({
              value: row.deviceId,
              label: `${row.label} · ${sourceLabel(row.source)}`,
            }))}
            onChange={setDeviceId}
            placeholder="Камера"
          />
          <video
            ref={videoRef}
            autoPlay
            muted
            playsInline
            style={{ width: "100%", background: "#111", maxHeight: "50vh" }}
            onClick={(event) => {
              const video = event.currentTarget;
              const box = video.getBoundingClientRect();
              const preview = thermalPreviewSize(video);
              setCursor({
                x: Math.round(((event.clientX - box.left) / box.width) * preview.width),
                y: Math.round(((event.clientY - box.top) / box.height) * preview.height),
              });
            }}
          />
          {camera?.source === "thermal" && (
            <Typography.Text>
              {thermal?.available
                ? `Центр ${formatCelsius(thermal.center)} · Максимум ${formatCelsius(thermal.max)} · Точка ${formatCelsius(thermal.cursor)}`
                : "Градусы недоступны: браузер не отдал сырой кадр тепловизора."}
            </Typography.Text>
          )}
          <Space wrap>
            {mode === "photo" ? (
              <Button type="primary" onClick={() => void takePhoto()}>
                Снять
              </Button>
            ) : (
              <Button type="primary" danger={recording} onClick={() => void toggleRecord()}>
                {recording ? "Остановить" : "Записать"}
              </Button>
            )}
            <input
              ref={fileRef}
              type="file"
              accept={mode === "photo" ? "image/jpeg,image/png" : "video/webm,video/mp4"}
              hidden
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                if (!file) return;
                void (async () => {
                  if (file.type.startsWith("video/")) {
                    const duration = await videoDuration(file);
                    if (Number.isFinite(duration) && duration > 60.5) {
                      setError("Видео длиннее 60 секунд.");
                      return;
                    }
                  }
                  setDraft(file);
                })();
              }}
            />
            <Button disabled={recording} onClick={() => fileRef.current?.click()}>
              Выбрать файл
            </Button>
          </Space>
        </Space>
      )}
    </Modal>
  );
}
