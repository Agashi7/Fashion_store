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
    // On a phone the label is visually hidden (still the link's name) so the
    // header stays one row in both languages — Tamil labels are much longer.
    <Link href={loggedIn ? "/account" : "/login"} className="flex items-center gap-1.5 text-sm font-medium text-ink hover:text-accent">
      <svg className="sm:hidden" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
        <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
        <circle cx="12" cy="7" r="4" />
      </svg>
      <span className="sr-only sm:not-sr-only">{loggedIn ? t("account.link_account") : t("account.link_signin")}</span>
    </Link>
  );
}
