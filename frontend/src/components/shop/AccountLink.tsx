"use client";

import Link from "next/link";
import { useIsAuthenticated } from "@/lib/auth/tokens";

/** Header's "Sign in" / "Account" link.
 *
 * Deliberately just the hook, with none of the checkAuthOnMount() dance
 * the guarded layouts need: their problem is a *redirect* effect firing
 * on useIsAuthenticated's SSR-safe-false before the real value lands a
 * render later (see components/shop/AccountShell.tsx). Nothing here acts on the
 * value — it only picks a label and an href — so letting the hook settle
 * during hydration is correct, and keeps the link reactive to a logout
 * later in the session. */
export function AccountLink() {
  const loggedIn = useIsAuthenticated("customer");

  return (
    <Link href={loggedIn ? "/account" : "/login"} className="text-sm font-medium text-ink hover:text-accent">
      {loggedIn ? "Account" : "Sign in"}
    </Link>
  );
}
