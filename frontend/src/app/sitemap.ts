import type { MetadataRoute } from "next";
import { getPublicPage } from "@/lib/api/cms";
import { listProducts } from "@/lib/api/catalog";
import { getSiteUrl } from "@/lib/site";

// Rebuilt at most hourly. Never prerendered at build time against a live
// API: the catalog is fetched lazily on first request (and tolerates an
// outage by serving the static entries only).
export const revalidate = 3600;
export const dynamic = "force-dynamic";

const CMS_SLUGS = ["about-us", "shipping-policy", "return-policy", "privacy-policy", "terms-of-service", "contact-us"];
const PAGE_SIZE = 100; // the backend's maximum
const MAX_PRODUCTS = 5000; // a sitemap file holds 50,000 URLs; stay well inside

async function productEntries(origin: string): Promise<MetadataRoute.Sitemap> {
  const entries: MetadataRoute.Sitemap = [];
  try {
    for (let offset = 0; offset < MAX_PRODUCTS; offset += PAGE_SIZE) {
      const { items, total } = await listProducts({ sort: "newest", limit: PAGE_SIZE, offset });
      for (const product of items) entries.push({ url: `${origin}/products/${product.slug}`, changeFrequency: "weekly", priority: 0.8 });
      if (offset + PAGE_SIZE >= total || items.length === 0) break;
    }
  } catch {
    // Serve what was collected; the next regeneration heals it.
  }
  return entries;
}

async function cmsEntries(origin: string): Promise<MetadataRoute.Sitemap> {
  const results = await Promise.all(
    CMS_SLUGS.map(async (slug) => {
      try {
        const page = await getPublicPage(slug);
        return page ? { url: `${origin}/pages/${slug}`, lastModified: new Date(page.updated_at), changeFrequency: "monthly" as const, priority: 0.4 } : null;
      } catch {
        return null;
      }
    }),
  );
  return results.filter((entry): entry is NonNullable<typeof entry> => entry !== null);
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const origin = getSiteUrl().origin;
  const [products, pages] = await Promise.all([productEntries(origin), cmsEntries(origin)]);
  return [
    { url: `${origin}/`, changeFrequency: "daily", priority: 1 },
    { url: `${origin}/products`, changeFrequency: "daily", priority: 0.9 },
    { url: `${origin}/contact`, changeFrequency: "monthly", priority: 0.4 },
    ...products,
    ...pages,
  ];
}
