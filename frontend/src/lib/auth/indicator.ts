/** Pure (React-free) session-indicator helpers, shared by the browser code,
 * server components and proxy.ts. See tokens.ts for what the indicator is. */
export type AuthAudience = "customer" | "staff";

export const INDICATOR_COOKIES: Record<AuthAudience, string> = {
  customer: "fs_customer_auth",
  staff: "fs_staff_auth",
};

export function hasIndicator(cookieHeader: string | undefined | null, audience: AuthAudience): boolean {
  if (!cookieHeader) return false;
  return cookieHeader.split(/;\s*/).includes(`${INDICATOR_COOKIES[audience]}=1`);
}

