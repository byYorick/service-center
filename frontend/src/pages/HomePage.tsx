import { Typography, Space, Alert } from "antd";
import { useAuth } from "@/auth/useAuth";
import { ROLE_LABELS } from "@/shared/permissions";
import { useHealth } from "@/api/hooks/useHealth";

export function HomePage() {
  const { me } = useAuth();
  const health = useHealth();
  const roleLabel = me?.role ? (ROLE_LABELS[me.role] ?? me.role) : "без роли";

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          Добро пожаловать
          {me?.full_name || me?.username ? `, ${me.full_name || me.username}` : ""}
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          Роль: {roleLabel}. Выберите раздел в меню слева.
        </Typography.Paragraph>
      </div>

      {health.isError && (
        <Alert type="warning" showIcon message="Не удалось получить состояние API" />
      )}
      {health.data && (
        <Alert
          type={health.data.database ? "success" : "error"}
          showIcon
          message={`API: ${health.data.status}, база: ${health.data.database ? "доступна" : "недоступна"}`}
        />
      )}
    </Space>
  );
}
