import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AccountShell } from "@/components/shop/AccountShell";
import type { Customer } from "@/lib/api/account";
import { serverGetOrNull } from "@/lib/api/server";
import { NOINDEX } from "@/lib/site";

// The shell is a client component (sidebar interactions); this server layout
// renders it with the profile already in hand and carries the noindex
// directive for the whole /account tree. proxy.ts guarantees a session
// indicator exists; the profile fetch is best-effort furniture — pages do the
// real, redirecting auth check.
export const metadata: Metadata = { title: "My account", robots: NOINDEX };

export default async function AccountLayout({ children }: { children: ReactNode }) {
  const customer = await serverGetOrNull<Customer>("customer", "/customers/me");
  return <AccountShell initialCustomer={customer}>{children}</AccountShell>;
}
