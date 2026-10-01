/**
 * Session state for the two auth audiences this backend issues — a customer
 * OTP/Google/email session and a staff/owner admin session (TokenAudience in
 * the backend's app/core/security.py).
 *
 * The tokens themselves are NOT stored here anymore (F78). The backend sets
 * them as httpOnly cookies that no script can read; all this module sees is a
 * plain, non-secret *indicator* cookie (`fs_customer_auth` / `fs_staff_auth`)
 * the backend sets and clears alongside them. It answers "does a session
 * probably exist?" for the UI and for server rendering; whether it is really
 * valid is decided by the API on the next request (a dead session 401s, the
 * client then ends it — see create-client.ts).
 *
 * The two audiences keep distinct cookies, so a shopper browsing (shop)/ and
 * a staff member in (admin)/ in one browser never collide.
 */
import { useSyncExternalStore } from "react";

export type AuthAudience = "customer" | "staff";

export const INDICATOR_COOKIES: Record<AuthAudience, string> = {
  customer: "fs_customer_auth",
  staff: "fs_staff_auth",
};

export function hasIndicator(cookieHeader: string | undefined | null, audience: AuthAudience): boolean {
  if (!cookieHeader) return false;
  return cookieHeader.split(/;\s*/).includes(`${INDICATOR_COOKIES[audience]}=1`);
}

export function isAuthenticated(audience: AuthAudience): boolean {
  if (typeof document === "undefined") return false;
  return hasIndicator(document.cookie, audience);
}

const listeners = new Set<() => void>();

/** Tell subscribed components the session may have changed. Call after any
 * response that sets or clears the backend's session cookies (login,
 * logout, refresh failure). */
export function notifySessionChanged(): void {
  for (const listener of listeners) listener();
}

/** Client-side end of a session whose server side is already gone or being
 * torn down. The backend clears the httpOnly cookies itself on logout; this
 * covers the cases it could not (a refresh that failed on the network). */
export function endSession(audience: AuthAudience): void {
  if (typeof document !== "undefined") {
    document.cookie = `${INDICATOR_COOKIES[audience]}=; Max-Age=0; Path=/; SameSite=Lax`;
  }
  notifySessionChanged();
}

/**
 * React hook for "is this audience currently logged in," backed by
 * useSyncExternalStore: server and first client render agree on "not
 * authenticated" (no `document` on the server), and it re-renders live when
 * notifySessionChanged() fires (e.g. a refresh failing mid-page).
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
 * useIsAuthenticated()'s snapshot is "false" through hydration and only
 * self-corrects a render later, so a redirect effect keyed off the hook alone
 * can bounce an already-logged-in visitor to the login page. This reads the
 * cookie directly, giving the true answer on the effect's very first run.
 * `onResult` is a separate function so the caller's effect is a call to an
 * external function (what keeps react-hooks/set-state-in-effect quiet).
 */
export function checkAuthOnMount(audience: AuthAudience, onResult: (loggedIn: boolean) => void): void {
  onResult(isAuthenticated(audience));
}

const LEGACY_TOKEN_KEYS = [
  "fs_customer_access_token",
  "fs_customer_refresh_token",
  "fs_staff_access_token",
  "fs_staff_refresh_token",
];

/** Before F78 the JWTs lived in localStorage. Visitors who signed in under
 * that version still have them there; remove them so a token that is no longer
 * used is not left sitting where any injected script could read it. (Those
 * visitors sign in once more — the old tokens are not exchanged.) */
export function purgeLegacyTokens(): void {
  if (typeof window === "undefined") return;
  try {
    for (const key of LEGACY_TOKEN_KEYS) window.localStorage.removeItem(key);
  } catch {
    // storage unavailable (private mode / blocked): nothing to purge
  }
}
