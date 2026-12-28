import { Button, Input, Space } from "antd";
import Cropper from "cropperjs";
import { useCallback, useEffect, useRef, useState } from "react";

import { notification } from "@/shared/feedback";
import { imageToJpegUrl, type Label, type Stroke } from "./photoMarks";
import { PhotoStage } from "./PhotoStage";
import { fitFrame, useMediaView } from "./useMediaView";

type Tool = "crop" | "pencil" | "text";

export function PhotoEditor({
  blob,
  onCancel,
  onSave,
  onFrame,
}: {
  blob: Blob;
  onCancel: () => void;
  onSave: (file: Blob) => void;
  onFrame?: (size: { width: number; height: number }) => void;
}) {
  const imageRef = useRef<HTMLImageElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const cropper = useRef<Cropper | null>(null);

  const frameHandler = useRef(onFrame);
  const view = useMediaView();
  const [url, setUrl] = useState("");
  const [tool, setTool] = useState<Tool>("crop");
  const [caption, setCaption] = useState("");
  const [source, setSource] = useState<string>();
  const [strokes, setStrokes] = useState<Stroke[]>([]);
  const [labels, setLabels] = useState<Label[]>([]);
  const [frame, setFrame] = useState({ width: 640, height: 480 });
  const marking = tool !== "crop";
  frameHandler.current = onFrame;
  const rememberCropper = useCallback((instance: Cropper | null) => {
    cropper.current = instance;
  }, []);

  useEffect(() => {
    const objectUrl = URL.createObjectURL(blob);
    setUrl(objectUrl);
    const image = new Image();
    image.onload = () => {
      const next = fitFrame(image.width, image.height);
      setFrame(next);
      frameHandler.current?.(next);
    };
    image.src = objectUrl;
    return () => URL.revokeObjectURL(objectUrl);
  }, [blob]);

  async function currentFrame() {
    const selection = cropper.current?.getCropperSelection();
    const image = cropper.current?.getCropperImage();
    if (!selection || !image || !selection.width || !selection.height) throw new Error();
    await image.$ready();
    // Масштаб экрана не должен определять разрешение снимка.
    const [a, b] = image.$getTransform();
    const scale = Math.min(
      1 / Math.hypot(a, b),
      Math.sqrt(16000000 / (selection.width * selection.height)),
    );
    const canvas = await selection.$toCanvas({ width: selection.width * scale });
    if (!canvas.width || !canvas.height) throw new Error();
    return canvas;
  }

  async function edit(action: () => Promise<void>) {
    try {
      await action();
    } catch {
      notification.error({ message: "Не удалось обработать фото. Проверьте область обрезки." });
    }
  }

  async function showWorkingImage(next: string) {
    const image = new Image();
    image.src = next;
    await image.decode();

    const fitted = fitFrame(image.width, image.height);
    setFrame(fitted);
    frameHandler.current?.(fitted);
    setSource(next);
    setUrl(next);
  }

  async function applyCrop() {
    if (marking && canvasRef.current) {
      await showWorkingImage(canvasRef.current.toDataURL("image/jpeg", 0.92));
      setStrokes([]);
      setLabels([]);
    } else {
      await showWorkingImage(imageToJpegUrl(await currentFrame()));
    }
    view.reset();
    setTool("crop");
  }

  async function startMarking(next: Tool) {
    if (tool === "crop") setSource(imageToJpegUrl(await currentFrame()));
    view.reset();
    setTool(next);
  }

  async function save() {
    const canvas = marking && canvasRef.current ? canvasRef.current : await currentFrame();
    const file = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.92),
    );
    if (!file) throw new Error();
    onSave(file);
  }

  function zoom(delta: number) {
    if (marking) {
      if (delta > 0) view.zoomIn();
      else view.zoomOut();
      return;
    }
    cropper.current?.getCropperImage()?.$zoom(delta);
  }

  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <PhotoStage
        url={url}
        tool={tool}
        caption={caption}
        source={source}
        strokes={strokes}
        labels={labels}
        frame={frame}
        imageRef={imageRef}
        canvasRef={canvasRef}
        view={view}
        onCropper={rememberCropper}
        onStroke={setStrokes}
        onLabel={(label) => setLabels((current) => [...current, label])}
      />
      <Space wrap>
        <Button type={tool === "crop" ? "primary" : "default"} onClick={() => void edit(applyCrop)}>
          Обрезка
        </Button>
        <Button
          onClick={() => cropper.current?.getCropperImage()?.$rotate("90deg")}
          disabled={marking}
        >
          Повернуть
        </Button>
        <Button onClick={() => zoom(0.1)}>Увеличить</Button>
        <Button onClick={() => zoom(-0.1)}>Уменьшить</Button>
        <Button
          type={tool === "pencil" ? "primary" : "default"}
          onClick={() => void edit(() => startMarking("pencil"))}
        >
          Карандаш
        </Button>
        <Button
          type={tool === "text" ? "primary" : "default"}
          onClick={() => void edit(() => startMarking("text"))}
        >
          Текст
        </Button>
        {marking && (
          <Button
            onClick={() => {
              setStrokes([]);
              setLabels([]);
            }}
          >
            Стереть пометки
          </Button>
        )}
      </Space>
      <Input
        value={caption}
        maxLength={80}
        placeholder={tool === "text" ? "Введите текст и нажмите на фото" : "Текст для фото"}
        onChange={(event) => setCaption(event.target.value)}
      />
      <Space>
        <Button onClick={onCancel}>Переснять</Button>
        <Button type="primary" onClick={() => void edit(save)}>
          Сохранить
        </Button>
      </Space>
    </Space>
  );
}
