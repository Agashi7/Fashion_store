"use client";

import type { ReactNode } from "react";
import { LocaleProvider } from "@/lib/i18n/locale";

/** Single mount point for every client-side context — grows as later
 * phases add providers (e.g. a cart-hydration boundary in F3) without
 * layout.tsx itself needing to become a client component. */
export function AppProviders({ children }: { children: ReactNode }) {
  return <LocaleProvider>{children}</LocaleProvider>;
}
