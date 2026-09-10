/**
 * Axios client factory with a silent access-token refresh interceptor —
 * the Reconciled Spec's "Frontend — Next.js 16 Structure" names this
 * explicitly ("an Axios interceptor handles silent access-token refresh").
 *
 * Two instances exist (see index.ts), one per auth audience, rather than
 * one shared client that inspects the URL to decide which token to send:
 * (shop)/ code only ever imports `customerApi`, (admin)/ code only ever
 * imports `staffApi`, so there is no ambiguity to resolve per-request and
 * no risk of a staff action accidentally riding a customer token or vice
 * versa.
 */
import axios, { AxiosError, type AxiosInstance, type InternalAxiosRequestConfig } from "axios";
import type { AuthAudience } from "@/lib/auth/tokens";
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from "@/lib/auth/tokens";

const API_BASE_URL = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"}/api/v1`;

const REFRESH_PATH: Record<AuthAudience, string> = {
  customer: "/customers/token/refresh",
  staff: "/staff/auth/refresh",
};

interface RefreshResponse {
  access_token: string;
  refresh_token: string;
}

// One in-flight refresh call per audience, shared by every request that
// 401s while it's pending — without this, N concurrent requests hitting
// an expired token would each fire their own refresh call, and every
// refresh rotates the refresh token itself (see the backend's blacklist
// note in staff/router.py's logout), so only the first would actually
// succeed and the rest would fail spuriously.
const refreshInFlight: Partial<Record<AuthAudience, Promise<string>>> = {};

async function refreshAccessToken(audience: AuthAudience): Promise<string> {
  const existing = refreshInFlight[audience];
  if (existing) return existing;

  const refreshToken = getRefreshToken(audience);
  if (!refreshToken) {
    return Promise.reject(new Error(`No ${audience} refresh token available`));
  }

  const promise = axios
    .post<RefreshResponse>(`${API_BASE_URL}${REFRESH_PATH[audience]}`, { refresh_token: refreshToken })
    .then((res) => {
      setTokens(audience, res.data.access_token, res.data.refresh_token);
      return res.data.access_token;
    })
    .catch((err) => {
      clearTokens(audience);
      throw err;
    })
    .finally(() => {
      delete refreshInFlight[audience];
    });

  refreshInFlight[audience] = promise;
  return promise;
}

// Marks a request as already retried once, so a still-401 response after
// a successful refresh fails through instead of looping forever.
interface RetryableConfig extends InternalAxiosRequestConfig {
  _retried?: boolean;
}

export function createApiClient(audience: AuthAudience): AxiosInstance {
  const client = axios.create({ baseURL: API_BASE_URL });

  client.interceptors.request.use((config) => {
    const token = getAccessToken(audience);
    if (token) {
      config.headers.set("Authorization", `Bearer ${token}`);
    }
    return config;
  });

  client.interceptors.response.use(
    (response) => response,
    async (error: AxiosError) => {
      const config = error.config as RetryableConfig | undefined;
      const isRefreshCall = config?.url?.includes(REFRESH_PATH[audience]);

      if (error.response?.status !== 401 || !config || config._retried || isRefreshCall) {
        throw error;
      }

      config._retried = true;
      const newAccessToken = await refreshAccessToken(audience); // rejects straight through on failure
      config.headers.set("Authorization", `Bearer ${newAccessToken}`);
      return client(config);
    },
  );

  return client;
}
