/**
 * Staff/owner auth flows for the (admin)/ route group — Module 13.1.
 * Distinct from customer auth: identifier is phone-or-email (not OTP),
 * and logout is a real server call that blacklists both the access and
 * refresh token (staff/router.py's /auth/logout) rather than a purely
 * client-side token clear — appropriate for an admin session with
 * mutation/financial-data access.
 */
import { staffApi } from "@/lib/api";
import { endSession, notifySessionChanged } from "@/lib/auth/tokens";

/** The backend answers in cookie mode: the session cookies are set on the
 * response and the body carries no tokens. */
export async function loginStaff(identifier: string, password: string): Promise<void> {
  await staffApi.post("/staff/auth/login", { identifier, password });
  notifySessionChanged();
}

export async function logoutStaff(): Promise<void> {
  try {
    // Cookie mode: the backend revokes both tokens from the cookies and clears them.
    await staffApi.post("/staff/auth/logout");
  } finally {
    // End the session client-side even if the server call fails (network
    // drop, already expired) — a stuck "logged in" UI is worse than a
    // session that lapses server-side on its own.
    endSession("staff");
  }
}
