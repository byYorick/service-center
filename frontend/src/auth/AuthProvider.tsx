import { rememberRepair } from "@/shared/lastRepair";
import { removeDraft } from "@/shared/intakeDraft";
import { storeAttempt } from "@/shared/intakeAttempt";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { fetchMe, useBootstrapAuth, useLogin, useLogout, useMe } from "@/api/hooks/useAuth";
import { keys } from "@/api/keys";
import { asRole } from "@/api/types";
import { setAccessToken } from "@/api/token";
import { hasPermission as checkPermission } from "@/shared/permissions";
import { AuthContext, type AuthContextValue } from "./authContext";

function clearWorkplace() {
  storeAttempt(null);
  rememberRepair(null);
  removeDraft();
}

const sessionChannel =
  typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("service-center-session");

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [hasSession, setHasSession] = useState(false);
  const [bootstrapped, setBootstrapped] = useState(false);

  useEffect(() => {
    if (!sessionChannel) return;
    const onChange = () => {
      clearWorkplace();
      setAccessToken(null);
      queryClient.clear();
      window.location.replace("/login");
    };
    sessionChannel.addEventListener("message", onChange);
    return () => sessionChannel.removeEventListener("message", onChange);
  }, [queryClient]);

  const bootstrap = useBootstrapAuth();

  useEffect(() => {
    if (!bootstrap.isFetched) {
      return;
    }
    setHasSession(Boolean(bootstrap.data));
    setBootstrapped(true);
  }, [bootstrap.isFetched, bootstrap.data]);

  const meQuery = useMe(bootstrapped && hasSession);
  const loginMutation = useLogin();
  const logoutMutation = useLogout();

  const me = meQuery.data ?? null;

  const login = useCallback(
    async (username: string, password: string) => {
      await loginMutation.mutateAsync({ username, password });
      sessionChannel?.postMessage("changed");
      rememberRepair(null);
      setHasSession(true);
      await queryClient.fetchQuery({ queryKey: keys.auth.me, queryFn: fetchMe });
    },
    [loginMutation, queryClient],
  );

  const logout = useCallback(async () => {
    clearWorkplace();
    try {
      await logoutMutation.mutateAsync();
      sessionChannel?.postMessage("changed");
    } finally {
      setAccessToken(null);
      setHasSession(false);
    }
  }, [logoutMutation]);

  const value = useMemo<AuthContextValue>(
    () => ({
      me,
      role: asRole(me?.role ?? null),
      permissions: me?.permissions ?? [],
      isBootstrapping: !bootstrapped,
      isAuthenticated: Boolean(hasSession && me),
      isLoadingMe: hasSession && meQuery.isLoading,
      login,
      logout,
      hasPermission: (code) => checkPermission(me?.permissions, code),
    }),
    [me, bootstrapped, hasSession, meQuery.isLoading, login, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
