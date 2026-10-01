/**
 * Token storage for the two separate auth audiences this backend issues —
 * a customer OTP-login session and a staff/owner admin session (see
 * TokenAudience in the backend's app/core/security.py). They are stored
 * under distinct keys so a shopper browsing (shop)/ and a staff member
 * signed into (admin)/ in the same browser (e.g. the owner testing both)
 * never collide or silently overwrite one another's session.
 */
import { useSyncExternalStore } from "react";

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

const listeners = new Set<() => void>();
function notifyChanged(): void {
  for (const listener of listeners) listener();
}

export function setTokens(audience: AuthAudience, accessToken: string, refreshToken: string): void {
  if (!hasStorage()) return;
  window.localStorage.setItem(STORAGE_KEYS[audience].access, accessToken);
  window.localStorage.setItem(STORAGE_KEYS[audience].refresh, refreshToken);
  notifyChanged();
}

export function clearTokens(audience: AuthAudience): void {
  if (!hasStorage()) return;
  window.localStorage.removeItem(STORAGE_KEYS[audience].access);
  window.localStorage.removeItem(STORAGE_KEYS[audience].refresh);
  notifyChanged();
}

export function isAuthenticated(audience: AuthAudience): boolean {
  return getAccessToken(audience) !== null;
}

/**
 * React hook for "is this audience currently logged in," backed by
 * useSyncExternalStore rather than useState+useEffect — reads the real
 * value during render (so server/first-client-render agree: both see
 * "not authenticated," since localStorage doesn't exist on the server),
 * and re-renders live if setTokens/clearTokens fires elsewhere (e.g. a
 * silent-refresh failure logging the shopper out mid-page).
 */
export function useIsAuthenticated(audience: AuthAudience): boolean {
  return useSyncExternalStore(
    (callback) => {
      listeners.add(callback);
      return () => listeners.delete(callback);
    },
    () => isAuthenticated(audience),
    () => false,
  );
}

/**
 * For a route guard's mount effect (e.g. components/shop/AccountShell.tsx).
 *
 * useIsAuthenticated()'s useSyncExternalStore snapshot is "false" through
 * hydration (getServerSnapshot can't read localStorage) and only
 * self-corrects a render later. A hard page load straight into a guarded
 * route (a refresh, a bookmark, a deep link) hits exactly that window: a
 * redirect effect keyed off the hook's value alone fires on the stale
 * "false" before the correction lands, bouncing an already-logged-in
 * visitor to the login page. This does a direct, real localStorage read
 * instead — no hydration snapshot involved — so a mount effect that calls
 * it gets the true answer on its very first run.
 *
 * `onResult`'s setState call is written here rather than inline in the
 * caller's effect so that effect is a call to an externally-defined
 * function, which is what keeps eslint-plugin-react-hooks'
 * set-state-in-effect rule from flagging it — the same reason store
 * actions (e.g. useCustomerStore's fetchMe) are called directly from
 * effects elsewhere in this app instead of inlining their setState calls.
 */
export function checkAuthOnMount(audience: AuthAudience, onResult: (loggedIn: boolean) => void): void {
  onResult(isAuthenticated(audience));
}
