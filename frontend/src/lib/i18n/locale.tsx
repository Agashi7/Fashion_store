"use client";

/**
 * EN/TA language toggle — Module 1.9's "language toggle" on the PDP and
 * elsewhere. This is deliberately NOT full Next.js route-based i18n
 * (no /ta/... URL tree): the backend stores bilingual content as paired
 * columns on the same row (`products.name` / `products.name_ta`,
 * `categories.description` / `description_ta`, both nullable on the `_ta`
 * side — see app/modules/products/models.py), so the frontend's job is
 * just "which paired field to read," not routing or a translated UI
 * chrome. `pickLocalized` is the one place that decision is made.
 *
 * The stored preference is read via `useSyncExternalStore`, not a
 * `useEffect` + `setState` pair — localStorage is an external store, and
 * syncing to one synchronously inside an effect triggers a needless extra
 * render (flagged by eslint-plugin-react-hooks' set-state-in-effect
 * rule); `useSyncExternalStore` reads the real value during render itself
 * and falls back to "en" for the server/first-paint snapshot, so SSR and
 * the first client render always agree.
 */
import { createContext, useContext, useSyncExternalStore, type ReactNode } from "react";

export type Locale = "en" | "ta";

const STORAGE_KEY = "fs_locale";
const listeners = new Set<() => void>();

function subscribe(callback: () => void): () => void {
  listeners.add(callback);
  return () => listeners.delete(callback);
}

function getSnapshot(): Locale {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  return stored === "ta" ? "ta" : "en";
}

function getServerSnapshot(): Locale {
  return "en";
}

function writeLocale(next: Locale): void {
  window.localStorage.setItem(STORAGE_KEY, next);
  for (const listener of listeners) listener();
}

interface LocaleContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  toggleLocale: () => void;
}

const LocaleContext = createContext<LocaleContextValue | null>(null);

export function LocaleProvider({ children }: { children: ReactNode }) {
  const locale = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);

  const value: LocaleContextValue = {
    locale,
    setLocale: writeLocale,
    toggleLocale: () => writeLocale(locale === "en" ? "ta" : "en"),
  };

  return <LocaleContext.Provider value={value}>{children}</LocaleContext.Provider>;
}

export function useLocale(): LocaleContextValue {
  const ctx = useContext(LocaleContext);
  if (!ctx) throw new Error("useLocale must be used within a LocaleProvider");
  return ctx;
}

/**
 * Picks the Tamil field when the toggle is set to "ta" AND a translation
 * actually exists, falling back to English — `_ta` columns are nullable,
 * so a product without a Tamil translation yet must never render blank.
 */
export function pickLocalized(en: string, ta: string | null | undefined, locale: Locale): string {
  if (locale === "ta" && ta) return ta;
  return en;
}
