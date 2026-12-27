import { Button, Slider, Space, Typography } from "antd";
import { useEffect, useRef, useState } from "react";
import { recorderMime } from "@/media/record";

export function VideoEditor({
  blob,
  onCancel,
  onSave,
}: {
  blob: Blob;
  onCancel: () => void;
  onSave: (file: Blob) => void;
}) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const [url] = useState(() => URL.createObjectURL(blob));
  const [duration, setDuration] = useState(0);
  const [range, setRange] = useState<[number, number]>([0, 0]);
  const [busy, setBusy] = useState(false);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);

  async function save() {
    const video = videoRef.current;
    if (!video || duration <= 0) {
      onSave(blob);
      return;
    }
    if (range[0] <= 0.05 && range[1] >= duration - 0.05) {
      onSave(blob);
      return;
    }
    setBusy(true);
    try {
      const canvas = document.createElement("canvas");
      canvas.width = video.videoWidth || 640;
      canvas.height = video.videoHeight || 360;
      const context = canvas.getContext("2d");
      const stream = canvas.captureStream(25);
      const mimeType = recorderMime();
      const recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
      const chunks: Blob[] = [];
      const done = new Promise<Blob>((resolve, reject) => {
        recorder.ondataavailable = (event) => {
          if (event.data.size) chunks.push(event.data);
        };
        recorder.onerror = () => reject(new Error("Не удалось обрезать видео."));
        recorder.onstop = () =>
          resolve(new Blob(chunks, { type: recorder.mimeType || "video/webm" }));
      });
      recorder.start();
      video.currentTime = range[0];
      await video.play();
      await new Promise<void>((resolve) => {
        const draw = () => {
          if (!context || video.currentTime >= range[1] || video.ended) {
            video.pause();
            resolve();
            return;
          }
          context.drawImage(video, 0, 0, canvas.width, canvas.height);
          requestAnimationFrame(draw);
        };
        draw();
      });
      recorder.stop();
      onSave(await done);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <video
        ref={videoRef}
        src={url}
        controls
        style={{ width: "100%", maxHeight: "50vh" }}
        onLoadedMetadata={(event) => {
          const value = event.currentTarget.duration || 0;
          setDuration(value);
          setRange([0, value]);
        }}
      />
      <Typography.Text>Обрежьте начало и конец</Typography.Text>
      <Slider
        range
        min={0}
        max={duration || 1}
        step={0.1}
        value={range}
        onChange={(value) => setRange(value as [number, number])}
      />
      <Space>
        <Button onClick={onCancel}>Переснять</Button>
        <Button type="primary" loading={busy} onClick={() => void save()}>
          Сохранить
        </Button>
      </Space>
    </Space>
  );
}
