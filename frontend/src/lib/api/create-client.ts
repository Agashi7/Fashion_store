/**
 * Axios client factory with a silent session-refresh interceptor — the
 * Reconciled Spec's "Frontend — Next.js 16 Structure" names this explicitly
 * ("an Axios interceptor handles silent access-token refresh").
 *
 * F78: sessions are httpOnly cookies, not tokens held by JavaScript. Every
 * request goes to the same-origin `/api/v1/...` path (proxied to the backend
 * by next.config.ts in development and by nginx in production — see
 * deploy/nginx.conf), so the browser attaches the cookies by itself. Two
 * headers mark the request as ours: `X-Auth-Mode: cookie` asks the backend
 * to answer logins with cookies rather than body tokens, and
 * `X-CSRF-Protection: 1` is the CSRF defence the backend requires on cookie-
 * authenticated writes (a cross-site page cannot add a custom header).
 *
 * Two instances exist (see index.ts), one per auth audience, rather than one
 * shared client that inspects the URL: (shop)/ code only ever imports
 * `customerApi`, (admin)/ code only ever imports `staffApi`, so a staff
 * action can never ride a customer session or vice versa.
 */
import axios, { AxiosError, type AxiosInstance, type InternalAxiosRequestConfig } from "axios";
import type { AuthAudience } from "@/lib/auth/tokens";
import { endSession, notifySessionChanged } from "@/lib/auth/tokens";

// Browser: same-origin. Server (SSR of a client component, tests): the
// backend directly, since there is no origin to be relative to.
const BASE_URL =
  typeof window === "undefined"
    ? `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"}/api/v1`
    : "/api/v1";

const REFRESH_PATH: Record<AuthAudience, string> = {
  customer: "/customers/token/refresh",
  staff: "/staff/auth/refresh",
};

const SESSION_HEADERS = { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" };

// One in-flight refresh call per audience, shared by every request that 401s
// while it's pending — each refresh rotates the refresh token, so N
// concurrent refreshes would let only the first succeed and fail the rest.
const refreshInFlight: Partial<Record<AuthAudience, Promise<void>>> = {};

export function refreshSession(audience: AuthAudience): Promise<void> {
  const existing = refreshInFlight[audience];
  if (existing) return existing;

  const promise = axios
    .post(`${BASE_URL}${REFRESH_PATH[audience]}`, undefined, { withCredentials: true, headers: SESSION_HEADERS })
    .then(() => notifySessionChanged())
    .catch((err) => {
      endSession(audience);
      throw err;
    })
    .finally(() => {
      delete refreshInFlight[audience];
    });

  refreshInFlight[audience] = promise;
  return promise;
}

// Marks a request as already retried once, so a still-401 response after a
// successful refresh fails through instead of looping forever.
interface RetryableConfig extends InternalAxiosRequestConfig {
  _retried?: boolean;
}

export function createApiClient(audience: AuthAudience): AxiosInstance {
  const client = axios.create({ baseURL: BASE_URL, withCredentials: true, headers: SESSION_HEADERS });

  client.interceptors.response.use(
    (response) => response,
    async (error: AxiosError) => {
      const config = error.config as RetryableConfig | undefined;
      const isRefreshCall = config?.url?.includes(REFRESH_PATH[audience]);

      if (error.response?.status !== 401 || !config || config._retried || isRefreshCall) {
        throw error;
      }

      config._retried = true;
      try {
        await refreshSession(audience);
      } catch {
        throw error; // no usable session: surface the original 401 (the session is already ended)
      }
      return client(config);
    },
  );

  return client;
}
