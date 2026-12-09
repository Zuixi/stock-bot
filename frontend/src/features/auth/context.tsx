import React, { createContext, useCallback, useContext, useEffect, useRef } from "react";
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
const UNAUTH_CHECK_COOLDOWN_MS = 3_000;
const USER_PRIVATE_QUERY_ROOTS = new Set([
  "watchlist",
  "watchlists",
  "triage",
  "journal",
  "tags",
  "user-tags",
  "admin",
  "industries",
  "industry-dashboard",
  "industry-companies",
  "industry-knowledge",
  "industry-securities",
  "sentiment",
  "metrics",
  "content",
]);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const { user, isAuthenticated, isAuthReady, setUser, clearAuth, setAuthReady } = useAuthStore();
  const unauthInFlight = useRef(false);
  const lastUnauthCheckAt = useRef(0);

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
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    if (isLoading) return;
    if (data !== undefined) setUser(data);
    else if (isError) setAuthReady(true);
  }, [data, isLoading, isError, setUser, setAuthReady]);

  const resetSession = useCallback(() => {
    clearAuth();
    useWatchlistStore.getState().clear();
    // Write null into ["auth", "session"] instead of queryClient.clear() so React Query
    // does NOT immediately refetch /auth/session and cause a 401 -> 200 -> 401 flash loop.
    queryClient.setQueryData(["auth", "session"], null);
    queryClient.removeQueries({
      predicate: (q) => typeof q.queryKey[0] === "string" && USER_PRIVATE_QUERY_ROOTS.has(q.queryKey[0]),
    });
  }, [clearAuth, queryClient]);

  const handleUnauthorized = useCallback(() => {
    const now = Date.now();
    if (unauthInFlight.current || now - lastUnauthCheckAt.current < UNAUTH_CHECK_COOLDOWN_MS) {
      return;
    }
    unauthInFlight.current = true;
    lastUnauthCheckAt.current = now;
    void (async () => {
      try {
        const profile = await getSession({ skipAuth: true });
        if (profile) {
          // Cookie session is still valid (transient 401 on a single API); keep login stable.
          queryClient.setQueryData(["auth", "session"], profile);
          setUser(profile);
        } else {
          resetSession();
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          resetSession();
        }
      } finally {
        unauthInFlight.current = false;
      }
    })();
  }, [queryClient, resetSession, setUser]);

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
    window.addEventListener("auth:unauthorized", handleUnauthorized);
    window.addEventListener("auth:password-change-required", onMustChange);
    return () => {
      window.removeEventListener("auth:unauthorized", handleUnauthorized);
      window.removeEventListener("auth:password-change-required", onMustChange);
    };
  }, [handleUnauthorized]);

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
