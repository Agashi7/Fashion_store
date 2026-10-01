"use client";

import Link from "next/link";
import { useT } from "@/lib/i18n/LangProvider";
import { useIsAuthenticated } from "@/lib/auth/tokens";

/** Header's "Sign in" / "Account" link.
 *
 * Deliberately just the hook: the guarded shells' problem is a *redirect*
 * effect firing on useIsAuthenticated's SSR-safe-false before the real value
 * lands a render later (see components/shop/AccountShell.tsx, which reads the
 * cookie directly). Nothing here acts on the
 * value — it only picks a label and an href — so letting the hook settle
 * during hydration is correct, and keeps the link reactive to a logout
 * later in the session. */
export function AccountLink() {
  const t = useT();
  const loggedIn = useIsAuthenticated("customer");

  return (
    <Link href={loggedIn ? "/account" : "/login"} className="text-sm font-medium text-ink hover:text-accent">
      {loggedIn ? t("account.link_account") : t("account.link_signin")}
    </Link>
  );
}
