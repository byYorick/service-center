import { Modal } from "antd";
import { useEffect, useState } from "react";

import { MediaViewport } from "./MediaViewport";
import { fitFrame } from "./useMediaView";

export function MediaPreview({
  url,
  name,
  video,
  onClose,
}: {
  url: string;
  name: string;
  video: boolean;
  onClose: () => void;
}) {
  const [frame, setFrame] = useState({ width: 640, height: 400 });

  useEffect(() => {
    if (video) {
      setFrame(
        fitFrame(720, 405, {
          minSide: 420,
          maxWidth: Math.round(window.innerWidth * 0.8),
          maxHeight: Math.round(window.innerHeight * 0.7),
        }),
      );
      return;
    }
    const image = new Image();
    image.onload = () =>
      setFrame(
        fitFrame(image.width, image.height, {
          minSide: 420,
          maxWidth: Math.round(window.innerWidth * 0.8),
          maxHeight: Math.round(window.innerHeight * 0.7),
        }),
      );
    image.src = url;
  }, [url, video]);

  return (
    <Modal
      title={name}
      open
      footer={null}
      onCancel={onClose}
      width={Math.min(Math.max(frame.width + 48, 520), window.innerWidth - 24)}
    >
      <MediaViewport width="100%" height={frame.height}>
        {video ? (
          <video
            src={url}
            controls
            style={{ width: "100%", height: "100%", objectFit: "contain" }}
          />
        ) : (
          <img
            src={url}
            alt={name}
            style={{ width: "100%", height: "100%", objectFit: "contain" }}
          />
        )}
      </MediaViewport>
    </Modal>
  );
}
