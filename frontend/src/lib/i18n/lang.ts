/** The storefront's two languages. Product, category and CMS *content* is
 * translated by the backend (`?lang=`); this module and `messages/` cover the
 * interface text around it. The admin panel is deliberately English-only. */
export type Lang = "en" | "ta";

export const LANGS: readonly Lang[] = ["en", "ta"];
export const DEFAULT_LANG: Lang = "en";
export const LANG_COOKIE = "fs_lang";
export const LANG_COOKIE_MAX_AGE = 60 * 60 * 24 * 365;

export function parseLang(value: string | null | undefined): Lang | null {
  return value === "en" || value === "ta" ? value : null;
}

/** A page's own `?lang=` wins (a shared Tamil link), then the cookie, then English. */
export function resolveLang(searchParam: string | null | undefined, cookie: string | null | undefined): Lang {
  return parseLang(searchParam) ?? parseLang(cookie) ?? DEFAULT_LANG;
}

/** BCP-47 tag for Intl formatting. */
export const LOCALE: Record<Lang, string> = { en: "en-IN", ta: "ta-IN" };
