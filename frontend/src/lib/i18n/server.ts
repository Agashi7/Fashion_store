import { cookies } from "next/headers";
import { LANG_COOKIE, resolveLang, type Lang } from "./lang";
import { makeT, type TFunction } from "./translate";

/** The visitor's language in a server component. `proxy.ts` turns `?lang=` into
 * the cookie before any page renders, so the cookie is the single source. */
export async function getLang(): Promise<Lang> {
  return resolveLang(undefined, (await cookies()).get(LANG_COOKIE)?.value);
}

export async function getT(): Promise<{ lang: Lang; t: TFunction }> {
  const lang = await getLang();
  return { lang, t: makeT(lang) };
}
