import type { ReactNode } from "react";
import { LegacySessionCleanup } from "./LegacySessionCleanup";

/**
 * Single mount point for client-side context providers, grown as later
 * phases need one (e.g. a cart-hydration boundary in F3).
 *
 * F1 originally mounted a LocaleProvider here for an EN/TA preference
 * toggle, guessing the backend would want a persisted client-side
 * language choice. Building F2 against the real catalog endpoints showed
 * that's not how bilingual content actually works here: only the PDP is
 * localized, server-side, via a `?lang=` URL query param
 * (products/service.py::localize_product_detail) — the PLP has no
 * Tamil support at all in v1. A URL param needs no client state or
 * provider, so LocaleProvider was removed rather than kept as unused,
 * now-misleading infrastructure. See (shop)/products/[slug]/page.tsx.
 */
export function AppProviders({ children }: { children: ReactNode }) {
  return (
    <>
      <LegacySessionCleanup />
      {children}
    </>
  );
}
