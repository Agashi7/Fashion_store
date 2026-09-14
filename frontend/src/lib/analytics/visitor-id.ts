/**
 * F20 — a random, anonymous per-browser identity for the storefront
 * traffic count the admin dashboard needs (see backend
 * app/modules/analytics/models.py's own note on what this is and isn't:
 * never tied to a customer account, no page content or referrer
 * recorded). Client-generated and persisted, unlike the guest cart
 * token (lib/cart/guest-token.ts), which the backend issues — there's
 * nothing server-side to reconcile it with.
 */
const STORAGE_KEY = "fs_visitor_id";

export function getOrCreateVisitorId(): string | null {
  if (typeof window === "undefined") return null;
  const existing = window.localStorage.getItem(STORAGE_KEY);
  if (existing) return existing;
  const id = crypto.randomUUID();
  window.localStorage.setItem(STORAGE_KEY, id);
  return id;
}
