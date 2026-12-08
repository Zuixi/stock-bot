import { create } from "zustand";
import type { UserProfile } from "@/shared/api/auth";

export interface AuthState {
  user: UserProfile | null;
  isAuthenticated: boolean;
  isAuthReady: boolean;
  setUser: (user: UserProfile | null) => void;
  setAuthReady: (ready: boolean) => void;
  hasRole: (role: string | string[]) => boolean;
  hasPermission: (perm: string | string[]) => boolean;
  clearAuth: () => void;
}

const hasAny = (user: UserProfile | null, key: "roles" | "permissions", req: string | string[]) => {
  if (!user) return false;
  if (user.is_superuser) return true;
  const list = user[key];
  return (Array.isArray(req) ? req : [req]).some((item) => list?.includes(item));
};

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  isAuthenticated: false,
  isAuthReady: false,
  setUser: (user) => set({ user, isAuthenticated: !!user, isAuthReady: true }),
  setAuthReady: (ready) => set({ isAuthReady: ready }),
  hasRole: (role) => hasAny(get().user, "roles", role),
  hasPermission: (perm) => hasAny(get().user, "permissions", perm),
  clearAuth: () => set({ user: null, isAuthenticated: false, isAuthReady: true }),
}));
