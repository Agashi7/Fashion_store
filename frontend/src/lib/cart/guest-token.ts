/**
 * The anonymous cart identity — cart/router.py's own docstring: "A guest
 * cart is identified by the `X-Guest-Cart-Token` header. The first call
 * from a fresh guest device sends no header; the response's
 * `guest_session_token` is what the frontend then persists... and sends
 * back on every later request." Storage helpers only; the actual header
 * attachment lives in lib/api/index.ts's customerApi interceptor, since
 * every customer-audience request should carry it when present — a
 * logged-in request carries it harmlessly too (the backend's
 * get_or_create_cart prefers the authenticated customer when both are
 * present, see cart/service.py), and it's what login/OTP-verify send
 * along to merge the guest cart into the account (see
 * lib/auth/customer-auth.ts's verifyOtp/loginWithEmail).
 */
const STORAGE_KEY = "fs_guest_cart_token";

export function getGuestCartToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(STORAGE_KEY);
}

export function setGuestCartToken(token: string): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, token);
}

export function clearGuestCartToken(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(STORAGE_KEY);
}
