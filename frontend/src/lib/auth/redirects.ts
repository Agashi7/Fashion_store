import type { AuthAudience } from "@/lib/auth/indicator";

const AREA: Record<AuthAudience, string> = { customer: "/account", staff: "/admin" };
const FALLBACK: Record<AuthAudience, string> = { customer: "/account", staff: "/admin" };

/** Where a visitor may be sent back to after signing in or refreshing: a
 * same-origin path inside the audience's own area. Anything else (an absolute
 * URL, `//host`, a backslash trick, another area) falls back to the area home,
 * so `?next=` can never be used as an open redirect. */
export function safeNextPath(raw: string | null | undefined, audience: AuthAudience): string {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.includes("\\")) return FALLBACK[audience];
  const area = AREA[audience];
  const path = raw.split(/[?#]/, 1)[0];
  if (path !== area && !path.startsWith(`${area}/`)) return FALLBACK[audience];
  return raw;
}

export function loginUrl(audience: AuthAudience, next: string): string {
  const base = audience === "staff" ? "/admin/login" : "/login";
  return `${base}?next=${encodeURIComponent(next)}`;
}

/** A server-rendered page that finds the access cookie expired sends the
 * visitor here: the refresh cookie is only ever sent to the API's auth
 * endpoints, so only the browser (see app/session/refresh) can use it. */
export function refreshBridgeUrl(audience: AuthAudience, next: string): string {
  return `/session/refresh?aud=${audience}&next=${encodeURIComponent(next)}`;
}
