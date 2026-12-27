import { Button, Space, Typography } from "antd";
import { useState, type ReactNode } from "react";
import { MediaCapture, type CapturedMedia } from "./MediaCapture";

export function CaptureBar({
  disabled,
  items,
  onAdd,
  onRemove,
  leading,
}: {
  disabled?: boolean;
  items: CapturedMedia[];
  onAdd: (media: CapturedMedia) => void;
  onRemove?: (index: number) => void;
  leading?: ReactNode;
}) {
  const [mode, setMode] = useState<"photo" | "video">();
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        {leading}
        <Button disabled={disabled} onClick={() => setMode("photo")}>
          Снять фото
        </Button>
        <Button disabled={disabled} onClick={() => setMode("video")}>
          Записать видео
        </Button>
      </Space>
      {items.map((item, index) => (
        <Space key={`${item.file.name}-${index}`}>
          <Typography.Text>{item.file.name}</Typography.Text>
          {onRemove && (
            <Button type="link" onClick={() => onRemove(index)}>
              Убрать
            </Button>
          )}
        </Space>
      ))}
      {mode && (
        <MediaCapture
          mode={mode}
          close={() => setMode(undefined)}
          save={(media) => {
            onAdd(media);
            setMode(undefined);
          }}
        />
      )}
    </Space>
  );
}
