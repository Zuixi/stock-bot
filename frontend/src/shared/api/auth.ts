import { apiGet, apiPatch, apiPost, fetchCsrfToken, type RequestOptions } from "./client";

export interface UserProfile {
  id: string;
  username: string;
  email: string;
  display_name?: string | null;
  status: string;
  is_superuser: boolean;
  must_change_password: boolean;
  roles: string[];
  permissions: string[];
  last_login_at?: string | null;
  created_at: string;
}

export interface UpdateProfilePayload {
  username?: string;
  email?: string;
  display_name?: string;
}

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
}

export interface UserLoginPayload {
  username_or_email: string;
  password: string;
}

export interface AuthResponseData {
  user: UserProfile;
  expires_in: number;
}

export interface CsrfResponseData {
  csrf_token: string;
}

export interface SessionInfo {
  id: string;
  user_id: string;
  ip_address?: string | null;
  user_agent?: string | null;
  is_current: boolean;
  expires_at: string;
  last_active_at: string;
  created_at: string;
}

export const login = (payload: UserLoginPayload, options?: RequestOptions): Promise<AuthResponseData> =>
  apiPost<AuthResponseData>("/auth/login", payload, { skipAuth: true, ...options });

export const logout = (options?: RequestOptions): Promise<{ message: string }> =>
  apiPost<{ message: string }>("/auth/logout", {}, options);

export const getSession = (options?: RequestOptions): Promise<UserProfile> =>
  apiGet<UserProfile>("/auth/session", undefined, options);

export const getMe = (options?: RequestOptions): Promise<UserProfile> =>
  apiGet<UserProfile>("/auth/me", undefined, options);

export const updateProfile = (payload: UpdateProfilePayload, options?: RequestOptions): Promise<UserProfile> =>
  apiPatch<UserProfile>("/auth/profile", payload, options);

export const changePassword = (
  payload: ChangePasswordPayload,
  options?: RequestOptions
): Promise<{ message: string }> =>
  apiPost<{ message: string }>("/auth/change-password", payload, options);

export const getCsrf = (options?: RequestOptions): Promise<CsrfResponseData> =>
  apiGet<CsrfResponseData>("/auth/csrf", undefined, { skipAuth: true, skipCsrf: true, ...options });

export const listSessions = (options?: RequestOptions): Promise<SessionInfo[]> =>
  apiGet<SessionInfo[]>("/auth/sessions", undefined, options);

export { fetchCsrfToken };
