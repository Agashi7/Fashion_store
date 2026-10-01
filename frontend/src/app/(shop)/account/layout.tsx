import type { Metadata } from "next";
import type { ReactNode } from "react";
import { AccountShell } from "@/components/shop/AccountShell";
import { NOINDEX } from "@/lib/site";

// The shell is a client component (auth guard + sidebar); this server
// wrapper exists so the whole /account tree can carry a noindex directive.
export const metadata: Metadata = { title: "My account", robots: NOINDEX };

export default function AccountLayout({ children }: { children: ReactNode }) {
  return <AccountShell>{children}</AccountShell>;
}
