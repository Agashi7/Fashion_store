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

// A pentest pass found this called `crypto.randomUUID()` unconditionally
// — unavailable on a plain-HTTP origin (anything but localhost) in
// several real browsers, not just a hypothetical old one — and read/wrote
// localStorage with nothing catching the exception a blocked-storage
// browser (private mode, a locked-down policy) throws. Neither failure
// is a security concern (this id is anonymous and best-effort by
// design), but both reached the caller as an uncaught error instead of
// this function's own documented "no id available" contract.
function generateVisitorId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
}

export function getOrCreateVisitorId(): string | null {
  try {
    if (typeof window === "undefined") return null;
    const existing = window.localStorage.getItem(STORAGE_KEY);
    if (existing) return existing;
    const id = generateVisitorId();
    window.localStorage.setItem(STORAGE_KEY, id);
    return id;
  } catch {
    return null;
  }
}
