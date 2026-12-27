import { Table } from "@/components/AdaptiveTable";
import { Alert, Button, Select, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { cameraError, listCameras, sourceLabel, type CameraDevice } from "@/media/devices";
import { runCameraChecks, type CameraCheck } from "@/media/check";
import {
  CAMERA_ROLES,
  matchAssigned,
  readCameraSettings,
  saveCameraSettings,
  type CameraSettings,
} from "@/media/settings";
import { notification } from "@/shared/feedback";

const STATUS = { pass: "Пройдено", fail: "Не прошло", skip: "Пропущено" };

export function CameraSettingsPage() {
  const [cameras, setCameras] = useState<CameraDevice[]>([]);
  const [settings, setSettings] = useState<CameraSettings>(readCameraSettings);
  const [checks, setChecks] = useState<CameraCheck[]>();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);

  async function refresh() {
    setBusy(true);
    setError(undefined);
    try {
      setCameras(await listCameras());
    } catch (reason) {
      setError(cameraError(reason));
    } finally {
      setBusy(false);
    }
  }

  function assign(role: (typeof CAMERA_ROLES)[number], deviceId?: string) {
    const camera = cameras.find((row) => row.deviceId === deviceId);
    const next = {
      ...settings,
      [role]: camera ? { deviceId: camera.deviceId, label: camera.label } : undefined,
    };
    setSettings(next);
    saveCameraSettings(next);
  }

  return (
    <Space direction="vertical" size="middle" style={{ width: "100%", maxWidth: 760 }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        Камеры
      </Typography.Title>
      <Typography.Paragraph type="secondary">
        Настройки хранятся на этом компьютере. Назначьте веб-камеру, USB-микроскоп и тепловизор,
        затем запустите проверку.
      </Typography.Paragraph>
      {error && <Alert type="error" message={error} />}
      <Space wrap>
        <Button onClick={() => void refresh()} loading={busy}>
          Найти камеры
        </Button>
        <Button
          type="primary"
          loading={busy}
          onClick={() => {
            setBusy(true);
            void runCameraChecks()
              .then(setChecks)
              .catch((reason: unknown) => notification.error({ message: cameraError(reason) }))
              .finally(() => setBusy(false));
          }}
        >
          Проверить камеры
        </Button>
      </Space>
      {CAMERA_ROLES.map((role) => (
        <Space key={role} direction="vertical" style={{ width: "100%" }}>
          <Typography.Text>{sourceLabel(role)}</Typography.Text>
          <Select
            allowClear
            placeholder="Не назначена"
            style={{ width: "100%" }}
            value={matchAssigned(cameras, settings[role])?.deviceId}
            options={cameras.map((camera) => ({ value: camera.deviceId, label: camera.label }))}
            onChange={(value) => assign(role, value)}
          />
        </Space>
      ))}
      <Space direction="vertical" style={{ width: "100%" }}>
        <Typography.Text>Камера по умолчанию</Typography.Text>
        <Select
          style={{ width: "100%" }}
          value={settings.preferred}
          options={CAMERA_ROLES.map((role) => ({ value: role, label: sourceLabel(role) }))}
          onChange={(preferred) => {
            const next = { ...settings, preferred };
            setSettings(next);
            saveCameraSettings(next);
          }}
        />
      </Space>
      {checks && (
        <Table
          rowKey="name"
          size="small"
          pagination={false}
          dataSource={checks}
          columns={[
            { title: "Проверка", dataIndex: "name" },
            {
              title: "Итог",
              render: (_, row) => (
                <Tag
                  color={row.status === "pass" ? "success" : row.status === "fail" ? "error" : ""}
                >
                  {STATUS[row.status]}
                </Tag>
              ),
            },
            { title: "Что видно", dataIndex: "detail" },
          ]}
        />
      )}
    </Space>
  );
}
