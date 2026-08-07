import type { ReactNode } from "react";
import { useAuth } from "@/auth/useAuth";

type RoleGateProps = {
  permission: string;
  children: ReactNode;
  fallback?: ReactNode;
};

/** Скрывает UI по разрешению. Защита — на сервере (AR-16). */
export function RoleGate({ permission, children, fallback = null }: RoleGateProps) {
  const { hasPermission } = useAuth();
  if (!hasPermission(permission)) {
    return <>{fallback}</>;
  }
  return <>{children}</>;
}
