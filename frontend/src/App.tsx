import { Typography, Card, Spin, Alert, Space, Layout } from "antd";
import { useHealth } from "./api/hooks/useHealth";

const { Title, Text, Paragraph } = Typography;

export default function App() {
  const { data, isLoading, isError, error } = useHealth();

  return (
    <Layout>
      <Layout.Content>
        <Space direction="vertical" size="large">
          <div>
            <Title level={2}>Сервисный центр</Title>
            <Paragraph type="secondary">
              Каркас инфраструктуры (слой 01). Ниже — ответ <Text code>/api/v1/health</Text>.
            </Paragraph>
          </div>

          <Card title="Состояние API">
            {isLoading && <Spin tip="Загрузка…" />}
            {isError && (
              <Alert
                type="error"
                showIcon
                message="Не удалось получить health"
                description={error instanceof Error ? error.message : "Неизвестная ошибка"}
              />
            )}
            {data && (
              <Space direction="vertical">
                <Text>
                  Статус: <Text strong>{data.status}</Text>
                </Text>
                <Text>
                  База данных:{" "}
                  <Text strong type={data.database ? "success" : "danger"}>
                    {data.database ? "доступна" : "недоступна"}
                  </Text>
                </Text>
              </Space>
            )}
          </Card>
        </Space>
      </Layout.Content>
    </Layout>
  );
}
