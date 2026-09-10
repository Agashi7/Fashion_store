/**
 * Customer auth flows — Module 5 (OTP login/registration + guest checkout
 * by phone) and the email/password path. Thin wrappers over
 * `/api/v1/customers/*`; every call stores the returned tokens itself so
 * call sites never touch localStorage directly.
 */
import { customerApi } from "@/lib/api";
import { clearTokens, setTokens } from "@/lib/auth/tokens";
import type { ApiComponents } from "@/lib/api";

type TokenResponse = ApiComponents["schemas"]["CustomerTokenResponse"];

export async function requestOtp(phone: string): Promise<void> {
  await customerApi.post("/customers/otp/request", { phone });
}

/** `guestSessionToken`, when present, merges that guest cart into the
 * newly-authenticated account cart server-side (IDN-2) — read it from
 * the `x-guest-cart-token` the storefront already carries for the
 * anonymous cart (see WP05's cart flow) before calling this. */
export async function verifyOtp(
  phone: string,
  otp: string,
  guestSessionToken?: string | null,
): Promise<TokenResponse> {
  const { data } = await customerApi.post<TokenResponse>("/customers/otp/verify", {
    phone,
    otp,
    guest_session_token: guestSessionToken ?? null,
  });
  setTokens("customer", data.access_token, data.refresh_token);
  return data;
}

export async function registerWithEmail(input: {
  name: string;
  email: string;
  phone: string;
  password: string;
}): Promise<TokenResponse> {
  const { data } = await customerApi.post<TokenResponse>("/customers/register", input);
  setTokens("customer", data.access_token, data.refresh_token);
  return data;
}

export async function loginWithEmail(
  email: string,
  password: string,
  guestSessionToken?: string | null,
): Promise<TokenResponse> {
  const { data } = await customerApi.post<TokenResponse>("/customers/login", {
    email,
    password,
    guest_session_token: guestSessionToken ?? null,
  });
  setTokens("customer", data.access_token, data.refresh_token);
  return data;
}

export function logoutCustomer(): void {
  // No server-side customer logout/blacklist endpoint exists (only staff
  // has one, staff/router.py's /auth/logout) — clearing the local tokens
  // is the complete client-side logout for this audience.
  clearTokens("customer");
}
