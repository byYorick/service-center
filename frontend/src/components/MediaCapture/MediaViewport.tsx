import { Button, Space } from "antd";
import { type ReactNode } from "react";

import { useMediaView } from "./useMediaView";

export function MediaViewport({
  children,
  width,
  height,
}: {
  children: ReactNode;
  width?: number | string;
  height?: number | string;
}) {
  const view = useMediaView();
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Button onClick={view.zoomIn}>Увеличить</Button>
        <Button onClick={view.zoomOut}>Уменьшить</Button>
        <Button onClick={view.reset}>Сбросить</Button>
      </Space>
      <div
        style={{
          width: width ?? "100%",
          height: height ?? "60vh",
          overflow: "hidden",
          background: "#111",
          touchAction: "none",
          cursor: view.panning() ? "grabbing" : "grab",
        }}
        onWheel={view.onWheel}
        onPointerDown={view.onPointerDown}
        onPointerMove={view.onPointerMove}
        onPointerUp={view.onPointerUp}
        onPointerCancel={view.onPointerUp}
        onAuxClick={(event) => event.preventDefault()}
      >
        <div
          style={{
            width: "100%",
            height: "100%",
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            transform: `translate(${view.offset.x}px, ${view.offset.y}px) scale(${view.scale})`,
            transformOrigin: "center center",
          }}
        >
          {children}
        </div>
      </div>
    </Space>
  );
}
