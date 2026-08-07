import { createContext } from "react";
import type { Me, Role } from "@/api/types";

export type AuthContextValue = {
  me: Me | null;
  /** Основная роль из `me.role`, суженная до RoleEnum. */
  role: Role | null;
  permissions: string[];
  isBootstrapping: boolean;
  isAuthenticated: boolean;
  isLoadingMe: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  hasPermission: (code: string) => boolean;
};

export const AuthContext = createContext<AuthContextValue | null>(null);
