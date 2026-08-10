import { Flex, Spin } from "antd";
import { Navigate, useLocation } from "react-router-dom";
import type { ReactNode } from "react";
import { useAuth } from "@/auth/useAuth";

type ProtectedRouteProps = {
  children: ReactNode;
  permission?: string;
};

export function ProtectedRoute({ children, permission }: ProtectedRouteProps) {
  const { isBootstrapping, isAuthenticated, isLoadingMe, hasPermission } = useAuth();
  const location = useLocation();

  if (isBootstrapping || isLoadingMe) {
    return (
      <Flex align="center" justify="center" style={{ minHeight: "40vh" }}>
        <Spin size="large" tip="Загрузка…">
          <div style={{ padding: 48 }} />
        </Spin>
      </Flex>
    );
  }

  if (!isAuthenticated) {
    const next = `${location.pathname}${location.search}`;
    return <Navigate to={`/login?next=${encodeURIComponent(next)}`} replace />;
  }

  if (permission && !hasPermission(permission)) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
}
