/**
 * Customer auth flows — Module 5 (OTP login/registration + guest checkout
 * by phone) and the email/password path. Thin wrappers over
 * `/api/v1/customers/*`; every call stores the returned tokens itself so
 * call sites never touch localStorage directly.
 */
import { customerApi } from "@/lib/api";
import { clearTokens, getRefreshToken, setTokens } from "@/lib/auth/tokens";
import type { ApiComponents } from "@/lib/api";

type TokenResponse = ApiComponents["schemas"]["CustomerTokenResponse"];
type GoogleSignupRequired = ApiComponents["schemas"]["GoogleSignupRequiredOut"];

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

/** F18 — Google Sign-In. The backend can't tell in advance whether the
 * Google account matches an existing shopper, so this returns a tagged
 * union: `{ status: "logged_in" }` needs nothing further, while
 * `{ status: "signup_required" }` means a brand-new customer — Google
 * never hands back a phone number, and `customers.phone` is a real
 * NOT NULL/unique column the rest of the app depends on (WhatsApp
 * notifications), so the caller has to collect one and call
 * `completeGoogleSignup`. */
export type GoogleLoginResult =
  | { status: "logged_in" }
  | { status: "signup_required"; signupToken: string; email: string; name: string | null };

export async function loginWithGoogle(
  idToken: string,
  guestSessionToken?: string | null,
): Promise<GoogleLoginResult> {
  const { data } = await customerApi.post<TokenResponse | GoogleSignupRequired>("/customers/oauth/google", {
    id_token: idToken,
    guest_session_token: guestSessionToken ?? null,
  });
  if ("access_token" in data) {
    setTokens("customer", data.access_token, data.refresh_token);
    return { status: "logged_in" };
  }
  return { status: "signup_required", signupToken: data.signup_token, email: data.email, name: data.name ?? null };
}

/** `otp` is the code sent to `phone` via `requestOtp` — the backend
 * refuses to attach a phone number to a Google account without proof the
 * caller controls it. */
export async function completeGoogleSignup(
  signupToken: string,
  phone: string,
  otp: string,
  guestSessionToken?: string | null,
): Promise<void> {
  const { data } = await customerApi.post<TokenResponse>("/customers/oauth/google/complete", {
    signup_token: signupToken,
    phone,
    otp,
    guest_session_token: guestSessionToken ?? null,
  });
  setTokens("customer", data.access_token, data.refresh_token);
}

export async function logoutCustomer(): Promise<void> {
  const refreshToken = getRefreshToken("customer");
  try {
    await customerApi.post("/customers/logout", refreshToken ? { refresh_token: refreshToken } : undefined);
  } catch {
    // Revoking server-side is best-effort — a network drop or an already
    // expired session must never leave the shopper stuck "logged in".
  } finally {
    clearTokens("customer");
  }
}
