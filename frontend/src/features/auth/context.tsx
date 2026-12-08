import React, { createContext, useCallback, useContext, useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { getSession, logout as logoutApi, type UserProfile } from "@/shared/api/auth";
import { ApiError } from "@/shared/api/client";
import { useWatchlistStore } from "@/features/watchlist/store";
import { useAuthStore } from "./store";

interface AuthContextValue {
  user: UserProfile | null;
  isAuthenticated: boolean;
  isAuthReady: boolean;
  isLoading: boolean;
  sessionError: Error | null;
  retrySession: () => void;
  logout: () => Promise<void>;
  refetchUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const { user, isAuthenticated, isAuthReady, setUser, clearAuth, setAuthReady } = useAuthStore();

  const { data, isLoading, isError, error, refetch } = useQuery<UserProfile | null>({
    queryKey: ["auth", "session"],
    queryFn: async () => {
      try {
        return await getSession({ skipAuth: true });
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) return null;
        throw err;
      }
    },
    staleTime: 5 * 60 * 1000,
    retry: (count, err) => {
      const status = err instanceof ApiError ? err.status : undefined;
      return !(status !== undefined && status >= 400 && status < 500) && count < 2;
    },
    retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
    refetchOnWindowFocus: true,
  });

  useEffect(() => {
    if (isLoading) return;
    if (data !== undefined) setUser(data);
    else if (isError) setAuthReady(true);
  }, [data, isLoading, isError, setUser, setAuthReady]);

  const resetSession = useCallback(() => {
    clearAuth();
    useWatchlistStore.getState().clear();
    queryClient.clear();
  }, [clearAuth, queryClient]);

  const logout = useCallback(async () => {
    try { await logoutApi({ skipAuth: true }); } catch { /* ignore */ } finally { resetSession(); }
  }, [resetSession]);

  const refetchUser = useCallback(async () => {
    const res = await refetch();
    if (res.isSuccess) setUser(res.data ?? null);
  }, [refetch, setUser]);

  const retrySession = useCallback(() => void refetch(), [refetch]);

  useEffect(() => {
    const onMustChange = () => window.location.assign("/change-password");
    window.addEventListener("auth:unauthorized", resetSession);
    window.addEventListener("auth:password-change-required", onMustChange);
    return () => {
      window.removeEventListener("auth:unauthorized", resetSession);
      window.removeEventListener("auth:password-change-required", onMustChange);
    };
  }, [resetSession]);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated,
        isAuthReady: isAuthReady && !isLoading,
        isLoading,
        sessionError: isError ? ((error as Error | null) ?? new Error("会话探测失败")) : null,
        retrySession,
        logout,
        refetchUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
