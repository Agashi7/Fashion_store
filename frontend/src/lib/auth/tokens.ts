/**
 * Token storage for the two separate auth audiences this backend issues —
 * a customer OTP-login session and a staff/owner admin session (see
 * TokenAudience in the backend's app/core/security.py). They are stored
 * under distinct keys so a shopper browsing (shop)/ and a staff member
 * signed into (admin)/ in the same browser (e.g. the owner testing both)
 * never collide or silently overwrite one another's session.
 */

export type AuthAudience = "customer" | "staff";

const STORAGE_KEYS: Record<AuthAudience, { access: string; refresh: string }> = {
  customer: { access: "fs_customer_access_token", refresh: "fs_customer_refresh_token" },
  staff: { access: "fs_staff_access_token", refresh: "fs_staff_refresh_token" },
};

// Guards every call for SSR/RSC — these helpers are also imported by
// audience-scoped API clients that Server Components may touch before any
// `window` exists.
function hasStorage(): boolean {
  return typeof window !== "undefined";
}

export function getAccessToken(audience: AuthAudience): string | null {
  if (!hasStorage()) return null;
  return window.localStorage.getItem(STORAGE_KEYS[audience].access);
}

export function getRefreshToken(audience: AuthAudience): string | null {
  if (!hasStorage()) return null;
  return window.localStorage.getItem(STORAGE_KEYS[audience].refresh);
}

export function setTokens(audience: AuthAudience, accessToken: string, refreshToken: string): void {
  if (!hasStorage()) return;
  window.localStorage.setItem(STORAGE_KEYS[audience].access, accessToken);
  window.localStorage.setItem(STORAGE_KEYS[audience].refresh, refreshToken);
}

export function clearTokens(audience: AuthAudience): void {
  if (!hasStorage()) return;
  window.localStorage.removeItem(STORAGE_KEYS[audience].access);
  window.localStorage.removeItem(STORAGE_KEYS[audience].refresh);
}

export function isAuthenticated(audience: AuthAudience): boolean {
  return getAccessToken(audience) !== null;
}
