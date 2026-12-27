import { Button, Input, Space } from "antd";
import Cropper from "cropperjs";
import { useEffect, useRef, useState } from "react";

export function PhotoEditor({
  blob,
  onCancel,
  onSave,
}: {
  blob: Blob;
  onCancel: () => void;
  onSave: (file: Blob) => void;
}) {
  const imageRef = useRef<HTMLImageElement>(null);
  const cropper = useRef<Cropper | null>(null);
  const [url] = useState(() => URL.createObjectURL(blob));
  const [caption, setCaption] = useState("");
  const [arrow, setArrow] = useState(false);
  useEffect(() => () => URL.revokeObjectURL(url), [url]);
  useEffect(() => {
    const image = imageRef.current;
    if (!image) return;
    const instance = new Cropper(image);
    cropper.current = instance;
    return () => {
      instance.destroy();
      cropper.current = null;
    };
  }, [url]);

  async function save() {
    const selection = cropper.current?.getCropperSelection();
    const cropped = selection ? await selection.$toCanvas() : null;
    const source = cropped ?? imageRef.current;
    if (!source) return;
    const canvas = document.createElement("canvas");
    canvas.width = "width" in source ? source.width : 0;
    canvas.height = "height" in source ? source.height : 0;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.drawImage(source, 0, 0);
    if (arrow) {
      context.strokeStyle = "#d4380d";
      context.lineWidth = Math.max(3, canvas.width / 180);
      context.beginPath();
      context.moveTo(canvas.width * 0.2, canvas.height * 0.75);
      context.lineTo(canvas.width * 0.7, canvas.height * 0.35);
      context.stroke();
    }
    if (caption.trim()) {
      context.fillStyle = "#111";
      context.font = `${Math.max(16, canvas.width / 28)}px sans-serif`;
      context.fillText(caption.trim(), 16, canvas.height - 20);
    }
    const file = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/jpeg", 0.92),
    );
    if (file) onSave(file);
  }

  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <div style={{ maxHeight: "50vh", overflow: "hidden" }}>
        <img ref={imageRef} src={url} alt="Кадр для правки" style={{ maxWidth: "100%" }} />
      </div>
      <Space wrap>
        <Button onClick={() => cropper.current?.getCropperImage()?.$rotate("90deg")}>
          Повернуть
        </Button>
        <Button type={arrow ? "primary" : "default"} onClick={() => setArrow((value) => !value)}>
          Стрелка
        </Button>
      </Space>
      <Input
        value={caption}
        maxLength={80}
        placeholder="Подпись на фото"
        onChange={(event) => setCaption(event.target.value)}
      />
      <Space>
        <Button onClick={onCancel}>Переснять</Button>
        <Button type="primary" onClick={() => void save()}>
          Сохранить
        </Button>
      </Space>
    </Space>
  );
}
