import { Alert, Button, Card, Flex, Form, Input, Typography } from "antd";
import { useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { getApiErrorDetail } from "@/api/errors";
import { useAuth } from "@/auth/useAuth";

type LoginForm = {
  username: string;
  password: string;
};

export function LoginPage() {
  const { login, isAuthenticated, isBootstrapping } = useAuth();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (isBootstrapping) {
    return null;
  }

  if (isAuthenticated) {
    const next = searchParams.get("next") || "/";
    return <Navigate to={next} replace />;
  }

  return (
    <Flex align="center" justify="center" style={{ minHeight: "100vh", padding: 24 }}>
      <Card title="Вход в систему" style={{ width: 400, maxWidth: "100%" }}>
        <Typography.Paragraph type="secondary">
          Укажите логин и пароль сотрудника.
        </Typography.Paragraph>
        {formError && (
          <Alert type="error" showIcon message={formError} style={{ marginBottom: 16 }} />
        )}
        <Form<LoginForm>
          layout="vertical"
          onFinish={async (values) => {
            setFormError(null);
            setSubmitting(true);
            try {
              await login(values.username, values.password);
              const next = searchParams.get("next") || "/";
              navigate(next, { replace: true });
            } catch (error) {
              setFormError(getApiErrorDetail(error, "Не удалось войти"));
            } finally {
              setSubmitting(false);
            }
          }}
        >
          <Form.Item
            label="Логин"
            name="username"
            rules={[{ required: true, message: "Введите логин" }]}
          >
            <Input autoComplete="username" autoFocus />
          </Form.Item>
          <Form.Item
            label="Пароль"
            name="password"
            rules={[{ required: true, message: "Введите пароль" }]}
          >
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit" loading={submitting} block>
              Войти
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </Flex>
  );
}
