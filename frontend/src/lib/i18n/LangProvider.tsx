"use client";

import { createContext, useContext, useMemo, type ReactNode } from "react";
import type { Lang } from "./lang";
import { makeT, type TFunction } from "./translate";

const LangContext = createContext<Lang>("en");

/** Mounted once in the root layout with the language the server resolved, so
 * client components render the same text the server did (no hydration drift). */
export function LangProvider({ lang, children }: { lang: Lang; children: ReactNode }) {
  return <LangContext.Provider value={lang}>{children}</LangContext.Provider>;
}

export function useLang(): Lang {
  return useContext(LangContext);
}

export function useT(): TFunction {
  const lang = useLang();
  return useMemo(() => makeT(lang), [lang]);
}
