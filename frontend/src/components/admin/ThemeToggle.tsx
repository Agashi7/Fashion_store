"use client";

import { useEffect, useState } from "react";
import { applyTheme, getEffectiveTheme, type Theme } from "@/lib/theme/theme";

/** A real manual light/dark override (see lib/theme/theme.ts), not a
 * decorative icon — toggling it actually flips `--color-*` for the
 * whole app and persists across reloads. */
export function ThemeToggle() {
  // Server-rendered as light (matches the SSR-safe default everywhere
  // else in this app); the real value lands a render later, once the
  // pre-hydration script (root layout.tsx) and this mount have both run.
  const [theme, setTheme] = useState<Theme>("light");

  useEffect(() => {
    // A genuine "read an external system once on mount" case (the
    // rule's own guidance names this as legitimate) — getEffectiveTheme
    // reads localStorage/matchMedia, neither available during SSR, so
    // this can't be a lazy useState initializer without a hydration
    // mismatch (same reasoning as lib/auth/tokens.ts's useIsAuthenticated,
    // which reaches for useSyncExternalStore instead; this button's
    // initial icon is cosmetic enough not to warrant that machinery).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setTheme(getEffectiveTheme());
  }, []);

  function toggle() {
    const next: Theme = theme === "dark" ? "light" : "dark";
    applyTheme(next);
    setTheme(next);
  }

  return (
    <button
      type="button"
      onClick={toggle}
      aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
      className="flex h-9 w-9 items-center justify-center rounded-full border border-line text-ink-soft hover:bg-bg"
    >
      {theme === "dark" ? (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
        </svg>
      ) : (
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79Z" />
        </svg>
      )}
    </button>
  );
}
