import type { Metadata } from "next";
import { CategoryBento } from "@/components/shop/home/CategoryBento";
import { FactsBand } from "@/components/shop/home/FactsBand";
import { Hero } from "@/components/shop/home/Hero";
import { NewArrivalsRail } from "@/components/shop/home/NewArrivalsRail";
import { Signup } from "@/components/shop/home/Signup";
import { Story } from "@/components/shop/home/Story";
import { Testimonials, collectTestimonials } from "@/components/shop/home/testimonials";
import { listActiveBanners } from "@/lib/api/banners";
import { getCategoryTree, listProducts } from "@/lib/api/catalog";
import { getPublicPage } from "@/lib/api/cms";
import { endOfMonthIso, lastMomentOf } from "@/lib/deal";
import { formatDayMonth } from "@/lib/format";
import { getT } from "@/lib/i18n/server";

const NEW_ARRIVALS_COUNT = 6;

// No searchParams and no dynamic route segment here (unlike /products or
// the PDP), so Next.js would otherwise statically prerender this page at
// BUILD time — running these fetches against whatever backend happens to
// be reachable during `next build` and baking that snapshot in. Store
// data (active banners, new arrivals, the best current discount, real
// reviews) has to be live per request; each request's own fetches still
// get catalog.ts/banners.ts's 60s `revalidate` caching independently.
export const dynamic = "force-dynamic";

export const metadata: Metadata = { alternates: { canonical: "/" } };

// (shop)/layout.tsx's `main` already centers and pads every page at
// max-w-6xl, so the sections here only own their vertical rhythm. The facts
// band is the one exception: it escapes with `.full-bleed` and brings its own
// inner container back.

export default async function Home() {
  const { lang, t } = await getT();
  const [banners, categoryTree, newArrivals, bestOffer, storyPage] = await Promise.all([
    listActiveBanners(),
    getCategoryTree(lang),
    listProducts({ sort: "newest", limit: NEW_ARRIVALS_COUNT, lang }),
    listProducts({ sort: "discount_desc", limit: 1, lang }),
    getPublicPage("about-us", lang),
  ]);

  const dealProduct = bestOffer.items[0]?.max_discount_percent > 0 ? bestOffer.items[0] : null;
  const testimonials = await collectTestimonials(newArrivals.items);

  const dealEndIso = endOfMonthIso();
  const dealEndLabel = formatDayMonth(lastMomentOf(dealEndIso), lang === "ta" ? "ta-IN" : "en-IN");
  const hasStoryPage = storyPage !== null;

  return (
    <div className="flex flex-col">
      <Hero banners={banners} categories={categoryTree} products={newArrivals.items} hasStoryPage={hasStoryPage} t={t} />
      <FactsBand t={t} />
      <CategoryBento categories={categoryTree} deal={dealProduct} dealEndIso={dealEndIso} dealEndLabel={dealEndLabel} t={t} />
      <NewArrivalsRail products={newArrivals.items} categories={categoryTree} t={t} />
      <Story hasStoryPage={hasStoryPage} t={t} />
      {testimonials.length > 0 && <Testimonials reviews={testimonials} t={t} />}
      <div className="pb-16">
        <Signup t={t} />
      </div>
    </div>
  );
}
