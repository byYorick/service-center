import { Alert, Card, Col, Row, Space, Spin, Statistic, Typography } from "antd";
import { Link } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useDashboard } from "@/api/hooks/useReports";
import { useHealth } from "@/api/hooks/useHealth";
import { useAuth } from "@/auth/useAuth";
import { ROLE_LABELS } from "@/shared/permissions";
import { formatMoney } from "@/shared/money";

function tileDisplayValue(key: string, value: string): string {
  if (key === "revenue_today") {
    return formatMoney(value);
  }
  return value;
}

/**
 * Главная: приветствие + плитки дашборда (один GET /reports/dashboard).
 * Каждая плитка ведёт по tiles[].href.
 */
export function HomePage() {
  const { me } = useAuth();
  const health = useHealth();
  const dashboard = useDashboard();
  const roleLabel = me?.role ? (ROLE_LABELS[me.role] ?? me.role) : "без роли";

  return (
    <Space direction="vertical" size="large" style={{ width: "100%" }}>
      <div>
        <Typography.Title level={3} style={{ marginTop: 0 }}>
          Добро пожаловать
          {me?.full_name || me?.username ? `, ${me.full_name || me.username}` : ""}
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          Роль: {roleLabel}. Выберите раздел в меню слева или плитку ниже.
        </Typography.Paragraph>
      </div>

      {dashboard.isError ? (
        <Alert
          type="warning"
          showIcon
          message={getApiErrorDetail(dashboard.error, "Не удалось загрузить дашборд")}
          description="Эндпоинт GET /reports/dashboard появится после слоя 14 API."
        />
      ) : null}

      {dashboard.isFetching && !dashboard.data ? <Spin /> : null}

      {dashboard.data?.tiles?.length ? (
        <Row gutter={[16, 16]}>
          {dashboard.data.tiles.map((tile) => (
            <Col key={tile.key} xs={24} sm={12} lg={8}>
              <Link to={tile.href} style={{ display: "block", height: "100%" }}>
                <Card hoverable size="small" style={{ height: "100%" }}>
                  <Statistic title={tile.title} value={tileDisplayValue(tile.key, tile.value)} />
                </Card>
              </Link>
            </Col>
          ))}
        </Row>
      ) : null}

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
