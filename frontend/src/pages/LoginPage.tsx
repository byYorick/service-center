import { ThemeSwitch } from "@/components/ThemeSwitch";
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
  const nextPath = searchParams.get("next");
  const next =
    nextPath?.startsWith("/") && !nextPath.startsWith("//") && !/[\\\s]/.test(nextPath)
      ? nextPath
      : "/";
  const [formError, setFormError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (isBootstrapping) {
    return null;
  }

  if (isAuthenticated) {
    return <Navigate to={next} replace />;
  }

  return (
    <Flex align="center" justify="center" style={{ minHeight: "100vh", padding: 24 }}>
      <Card
        extra={<ThemeSwitch />}
        title="Сервисный центр"
        style={{ width: 400, maxWidth: "100%" }}
      >
        <Typography.Paragraph type="secondary">Вход для сотрудников</Typography.Paragraph>
        {formError && (
          <Alert type="error" showIcon message={formError} style={{ marginBottom: 16 }} />
        )}
        <Form<LoginForm>
          layout="vertical"
          onFinish={async (values) => {
            if (submitting) return;
            setFormError(null);
            setSubmitting(true);
            try {
              await login(values.username.trim(), values.password);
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
            rules={[{ required: true, whitespace: true, message: "Введите логин" }]}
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
            <Button
              type="primary"
              htmlType="submit"
              aria-label="Войти"
              aria-busy={submitting}
              disabled={submitting}
              loading={submitting}
              block
            >
              Войти
            </Button>
          </Form.Item>
        </Form>
      </Card>
    </Flex>
  );
}
