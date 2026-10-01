/**
 * Authenticated server-side reads (F78). A server component forwards the
 * visitor's httpOnly access cookie straight to the backend, so a page can
 * arrive with its data already in the HTML instead of rendering an empty shell
 * and fetching after hydration.
 *
 * Only the access cookie is forwarded and only for GETs (no CSRF concern).
 * The refresh cookie is deliberately unreachable here: it is scoped to the
 * API's auth endpoints and never sent with page requests. So when the access
 * token has expired this redirects to /session/refresh, a tiny client page
 * that refreshes through the browser and sends the visitor straight back.
 */
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { loginUrl, refreshBridgeUrl } from "@/lib/auth/redirects";
import type { AuthAudience } from "@/lib/auth/indicator";

const API_ORIGIN = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

const ACCESS_COOKIE: Record<AuthAudience, string> = { customer: "fs_customer_at", staff: "fs_staff_at" };

export interface ServerGetOptions {
  /** The page being rendered, so a 401 can send the visitor back to it. */
  returnTo: string;
  /** Treat a 404 as Next's not-found page (for detail routes). */
  notFoundOn404?: boolean;
}

export async function serverGet<T>(audience: AuthAudience, path: string, options: ServerGetOptions): Promise<T> {
  const token = (await cookies()).get(ACCESS_COOKIE[audience])?.value;
  if (!token) redirect(refreshBridgeUrl(audience, options.returnTo));

  const res = await fetch(`${API_ORIGIN}/api/v1${path}`, {
    headers: { Cookie: `${ACCESS_COOKIE[audience]}=${token}`, Accept: "application/json" },
    cache: "no-store",
  });
  if (res.status === 401) redirect(refreshBridgeUrl(audience, options.returnTo));
  if (res.status === 403 && audience === "staff") redirect(loginUrl(audience, options.returnTo));
  // 422: a malformed id in the URL is as "not found" to the visitor as a missing one.
  if ((res.status === 404 || res.status === 422) && options.notFoundOn404) notFound();
  if (!res.ok) throw new Error(`GET ${path} failed: ${res.status}`);
  return (await res.json()) as T;
}

/** Same call, but a failure of any kind yields `null` instead of redirecting or
 * throwing — for shell furniture (a sidebar's profile card) that must never
 * take its page down; the client fills it in afterwards. */
export async function serverGetOrNull<T>(audience: AuthAudience, path: string): Promise<T | null> {
  const token = (await cookies()).get(ACCESS_COOKIE[audience])?.value;
  if (!token) return null;
  try {
    const res = await fetch(`${API_ORIGIN}/api/v1${path}`, {
      headers: { Cookie: `${ACCESS_COOKIE[audience]}=${token}`, Accept: "application/json" },
      cache: "no-store",
    });
    return res.ok ? ((await res.json()) as T) : null;
  } catch {
    return null;
  }
}
