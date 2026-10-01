/** Public origin of the storefront, used for absolute canonical / OpenGraph
 * / sitemap URLs. Not a secret. Set NEXT_PUBLIC_SITE_URL in production
 * (e.g. https://www.example.com, no trailing slash); the localhost
 * fallback keeps `next dev` and CI builds working without it. */
export const SITE_NAME = "Kovilpatti Silks";
export const SITE_DESCRIPTION = "Sarees, kurtas, and everyday wear from Kovilpatti, Tamil Nadu.";

export function getSiteUrl(): URL {
  const raw = process.env.NEXT_PUBLIC_SITE_URL?.trim();
  try {
    return new URL(raw || "http://localhost:3000");
  } catch {
    return new URL("http://localhost:3000");
  }
}

/** Robots directive for pages that must never be indexed (account, admin,
 * cart, checkout, login). `follow: false` too: nothing behind them is
 * meant to be discovered. */
export const NOINDEX = { index: false, follow: false } as const;
