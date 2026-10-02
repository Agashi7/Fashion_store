/**
 * Public CMS pages — Module 7.2. `GET /pages/{slug}` is public and
 * localized server-side by the `lang` query param, the same way the PDP
 * localizes (see catalog.ts's note on why `lang` only goes to endpoints
 * that actually implement it).
 *
 * Same plain-`fetch` + `revalidate` idiom as catalog.ts/banners.ts.
 */
import type { ApiComponents } from "@/lib/api";

const API_BASE_URL = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"}/api/v1`;
const REVALIDATE_SECONDS = 60;

export type CmsPage = ApiComponents["schemas"]["CmsPagePublicOut"];

/** Resolves to `null` for a slug the owner hasn't published yet, rather
 * than throwing: callers that link to a policy page (the footer, the home
 * page's "Read our story") need to know whether the page exists before
 * offering the link, and a missing page is an ordinary state for a store
 * still filling in its content, not an error. */
export async function getPublicPage(slug: string, lang: "en" | "ta" = "en"): Promise<CmsPage | null> {
  const res = await fetch(`${API_BASE_URL}/pages/${encodeURIComponent(slug)}?lang=${lang}`, {
    next: { revalidate: REVALIDATE_SECONDS },
  });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`GET /pages/${slug} failed: ${res.status}`);
  return res.json() as Promise<CmsPage>;
}

/** Slugs of the policy pages that exist (F83). The footer and the Contact
 * page link only to these, instead of to fixed slugs that 404 on a store
 * that hasn't written them yet. Fails soft: on an API error the links are
 * hidden rather than taking the whole page down with them. */
export async function listPublishedPageSlugs(): Promise<Set<string>> {
  try {
    const res = await fetch(`${API_BASE_URL}/pages`, { next: { revalidate: REVALIDATE_SECONDS } });
    if (!res.ok) return new Set();
    return new Set((await res.json()) as string[]);
  } catch {
    return new Set();
  }
}
