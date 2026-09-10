/**
 * Staff/owner auth flows for the (admin)/ route group — Module 13.1.
 * Distinct from customer auth: identifier is phone-or-email (not OTP),
 * and logout is a real server call that blacklists both the access and
 * refresh token (staff/router.py's /auth/logout) rather than a purely
 * client-side token clear — appropriate for an admin session with
 * mutation/financial-data access.
 */
import { staffApi } from "@/lib/api";
import { clearTokens, getRefreshToken, setTokens } from "@/lib/auth/tokens";
import type { ApiComponents } from "@/lib/api";

type TokenResponse = ApiComponents["schemas"]["StaffTokenResponse"];

export async function loginStaff(identifier: string, password: string): Promise<TokenResponse> {
  const { data } = await staffApi.post<TokenResponse>("/staff/auth/login", { identifier, password });
  setTokens("staff", data.access_token, data.refresh_token);
  return data;
}

export async function logoutStaff(): Promise<void> {
  const refreshToken = getRefreshToken("staff");
  try {
    await staffApi.post("/staff/auth/logout", refreshToken ? { refresh_token: refreshToken } : undefined);
  } finally {
    // Clear locally even if the server call fails (network drop, already
    // expired) — a stuck "logged in" client state is worse than a token
    // that stays valid server-side until its own expiry.
    clearTokens("staff");
  }
}
