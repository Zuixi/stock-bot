const BASE_URL = import.meta.env.VITE_API_BASE ?? "";

export interface ErrorResponse {
  code: string;
  message: string;
  details?: unknown;
  trace_id: string;
}

export class ApiError extends Error {
  public code: string;
  public status: number;
  public details?: unknown;
  public traceId?: string;

  constructor(status: number, message: string, code?: string, details?: unknown, traceId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code || `HTTP_${status}`;
    this.details = details;
    this.traceId = traceId;
  }
}

export interface RequestOptions {
  params?: Record<string, string | number | boolean | undefined | null>;
  skipAuth?: boolean;
  skipCsrf?: boolean;
}

export interface CamelizeOptions {
  /** Keys whose values are kept verbatim (neither keys nor nested values camelized). */
  skipKeys?: ReadonlySet<string>;
  /** Keys whose immediate dict keys stay verbatim while nested values are recursively camelized. */
  dictKeys?: ReadonlySet<string>;
}

const toCamelKey = (key: string): string =>
  key.replace(/_([a-z0-9])/g, (_, ch: string) => ch.toUpperCase());

export function camelizeKeys<T = unknown>(input: unknown, opts?: CamelizeOptions): T {
  if (Array.isArray(input)) return input.map((v) => camelizeKeys(v, opts)) as T;
  if (input === null || typeof input !== "object") return input as T;
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(input as Record<string, unknown>)) {
    const ck = toCamelKey(k);
    if (opts?.skipKeys?.has(k) || opts?.skipKeys?.has(ck)) {
      out[ck] = v;
    } else if (
      (opts?.dictKeys?.has(k) || opts?.dictKeys?.has(ck)) &&
      v !== null &&
      typeof v === "object" &&
      !Array.isArray(v)
    ) {
      const dict: Record<string, unknown> = {};
      for (const [dk, dv] of Object.entries(v as Record<string, unknown>)) {
        dict[dk] = camelizeKeys(dv, opts);
      }
      out[ck] = dict;
    } else {
      out[ck] = camelizeKeys(v, opts);
    }
  }
  return out as T;
}

let csrfPromise: Promise<string> | null = null;

export function getCsrfTokenFromCookie(): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(/(?:^|;\s*)stockbot_csrf=([^;]*)/);
  return match ? decodeURIComponent(match[1]) : null;
}

export async function fetchCsrfToken(): Promise<string> {
  const existing = getCsrfTokenFromCookie();
  if (existing) return existing;
  if (csrfPromise) return csrfPromise;
  csrfPromise = (async () => {
    try {
      const url = new URL(`${BASE_URL}/auth/csrf`, window.location.origin);
      const res = await fetch(url.toString(), { method: "GET", credentials: "include" });
      if (!res.ok) throw new Error("Failed to fetch CSRF token");
      const data = (await res.json()) as { csrf_token: string };
      return data.csrf_token;
    } finally {
      csrfPromise = null;
    }
  })();
  return csrfPromise;
}

export async function request<T>(
  path: string,
  init: RequestInit = {},
  options: RequestOptions = {}
): Promise<T> {
  const url = new URL(`${BASE_URL}${path}`, window.location.origin);
  if (options.params) {
    for (const [k, v] of Object.entries(options.params)) {
      if (v !== undefined && v !== null) url.searchParams.set(k, String(v));
    }
  }

  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (!headers.has("Accept")) headers.set("Accept", "application/json");
  if (init.body && typeof init.body === "string" && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "DELETE", "PATCH"].includes(method) && !options.skipCsrf) {
    let token = getCsrfTokenFromCookie();
    if (!token) {
      try {
        token = await fetchCsrfToken();
      } catch {
        // Fallback: continue without header or gateway will intercept
      }
    }
    if (token && !headers.has("X-CSRF-Token")) headers.set("X-CSRF-Token", token);
  }

  const response = await fetch(url.toString(), { ...init, method, headers, credentials: "include" });

  if (!response.ok) {
    let errorData: Partial<ErrorResponse> = {};
    try {
      errorData = await response.json();
    } catch {
      // Body is not JSON
    }
    const traceId =
      errorData.trace_id ||
      response.headers.get("X-Request-Id") ||
      response.headers.get("X-Trace-Id") ||
      undefined;
    const errorCode = errorData.code || `HTTP_${response.status}`;
    const errorMessage = errorData.message || response.statusText || "请求失败";

    if (response.status === 401 && !options.skipAuth && typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("auth:unauthorized", { detail: { status: 401, code: errorCode, message: errorMessage } })
      );
    }
    if (errorCode === "AUTH_PASSWORD_CHANGE_REQUIRED" && typeof window !== "undefined") {
      window.dispatchEvent(
        new CustomEvent("auth:password-change-required", { detail: { message: errorMessage } })
      );
    }
    throw new ApiError(response.status, errorMessage, errorCode, errorData.details, traceId);
  }

  return response.status === 204 ? ({} as T) : response.json();
}

const sendJson = <T>(method: string, path: string, body?: unknown, options: RequestOptions = {}) =>
  request<T>(path, { method, body: body !== undefined ? JSON.stringify(body) : undefined }, options);

export function apiGet<T>(
  path: string,
  params?: RequestOptions["params"],
  options: RequestOptions = {}
): Promise<T> {
  return request<T>(path, { method: "GET" }, { ...options, params });
}

export function apiGetCamel<T>(
  path: string,
  params?: RequestOptions["params"],
  options: RequestOptions & { camelize?: CamelizeOptions } = {}
): Promise<T> {
  const { camelize, ...reqOpts } = options;
  return apiGet<unknown>(path, params, reqOpts).then((raw) => camelizeKeys<T>(raw, camelize));
}

export const apiPost = <T>(path: string, body?: unknown, options?: RequestOptions) =>
  sendJson<T>("POST", path, body, options);

export const apiPut = <T>(path: string, body?: unknown, options?: RequestOptions) =>
  sendJson<T>("PUT", path, body, options);

export const apiPatch = <T>(path: string, body?: unknown, options?: RequestOptions) =>
  sendJson<T>("PATCH", path, body, options);

export const apiDelete = <T>(path: string, options: RequestOptions = {}) =>
  request<T>(path, { method: "DELETE" }, options);
