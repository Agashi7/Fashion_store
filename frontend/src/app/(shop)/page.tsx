import Image from "next/image";
import Link from "next/link";
import { ProductCard } from "@/components/shop/ProductCard";
import { listActiveBanners } from "@/lib/api/banners";
import { getCategoryTree, listProducts } from "@/lib/api/catalog";
import { formatInr } from "@/lib/format";

const NEW_ARRIVALS_COUNT = 8;
const MAX_TOP_LEVEL_CATEGORIES = 5;

// No searchParams and no dynamic route segment here (unlike /products or
// the PDP), so Next.js would otherwise try to statically prerender this
// page at BUILD time — running these fetches against whatever backend
// happens to be reachable during `next build`, then baking that one
// snapshot into the static output. Real store data (active banners,
// new arrivals, the best current discount) has to be live per request,
// not a build-time snapshot, so this opts out of static generation
// entirely; each request's own fetches still get catalog.ts/banners.ts's
// 60s `revalidate` caching independently of this route-level setting.
export const dynamic = "force-dynamic";

// F12 — the marketing home page, split off from the PLP (now /products,
// see CategoryChips/layout.tsx's search form/cart/checkout's "continue
// shopping" links, all repointed there in this same phase). Every
// section below either reads real data or states a real, static policy
// — see frontend/README.md's F12 notes for what was deliberately left
// out (a countdown-timer deal, site-wide testimonials, an anonymous
// WhatsApp opt-in form) because nothing in the backend genuinely backs
// it, rather than shipping fabricated content on the live storefront.
export default async function Home() {
  const [banners, categoryTree, newArrivals, bestOffer] = await Promise.all([
    listActiveBanners(),
    getCategoryTree(),
    listProducts({ sort: "newest", limit: NEW_ARRIVALS_COUNT }),
    listProducts({ sort: "discount_desc", limit: 1 }),
  ]);

  const topCategories = categoryTree.slice(0, MAX_TOP_LEVEL_CATEGORIES);
  const featuredDeal = bestOffer.items[0]?.max_discount_percent > 0 ? bestOffer.items[0] : null;

  return (
    <div className="flex flex-col gap-16 pb-8 sm:gap-20">
      {/* ---------- Hero — real active banners, or an honest fallback ---------- */}
      {banners.length > 0 ? (
        <section
          className={`grid gap-4 ${banners.length >= 3 ? "sm:grid-cols-3" : banners.length === 2 ? "sm:grid-cols-2" : ""}`}
        >
          {banners.slice(0, 3).map((banner) => (
            <Link
              key={banner.id}
              href={banner.link_url ?? "/products"}
              className="group relative block h-72 overflow-hidden rounded-lg bg-line sm:h-96"
            >
              <Image
                src={banner.image_url}
                alt={banner.title}
                fill
                sizes="(min-width: 640px) 33vw, 100vw"
                className="object-cover transition-transform group-hover:scale-[1.02]"
              />
              <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/60 to-transparent p-4">
                <span className="text-sm font-semibold text-white sm:text-base">{banner.title}</span>
              </div>
            </Link>
          ))}
        </section>
      ) : (
        <section className="flex flex-col items-center gap-4 rounded-lg border border-line bg-surface px-6 py-16 text-center">
          <h1 className="text-2xl font-semibold text-ink sm:text-3xl">Kovilpatti Silks</h1>
          <p className="max-w-md text-sm text-ink-soft">
            Sarees, kurtas, and everyday wear from Kovilpatti, Tamil Nadu — handwoven and sourced directly from
            weaver and tailoring families.
          </p>
          <Link href="/products" className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">
            Shop Now
          </Link>
        </section>
      )}

      {/* ---------- Craft / policy strip — real store policy, not decoration ---------- */}
      <section className="flex flex-wrap justify-between gap-4 border-y border-line py-5 sm:gap-6">
        <span className="text-xs font-medium text-ink-soft sm:text-sm">Handwoven in Kovilpatti</span>
        <span className="text-xs font-medium text-ink-soft sm:text-sm">Cash on Delivery Available</span>
        <span className="text-xs font-medium text-ink-soft sm:text-sm">7-Day Easy Returns</span>
        <span className="text-xs font-medium text-ink-soft sm:text-sm">WhatsApp Order Support</span>
      </section>

      {/* ---------- Best offer — a real discounted product, not a fabricated countdown ---------- */}
      {featuredDeal && (
        <section className="grid gap-8 sm:grid-cols-2 sm:items-center">
          <div className="relative aspect-[4/3] overflow-hidden rounded-lg bg-line">
            {featuredDeal.primary_image_url ? (
              <Image src={featuredDeal.primary_image_url} alt={featuredDeal.name} fill className="object-cover" sizes="(min-width: 640px) 50vw, 100vw" />
            ) : (
              <div className="flex h-full items-center justify-center text-sm text-ink-soft">No image yet</div>
            )}
            <span className="absolute left-4 top-4 rounded-full bg-danger px-3 py-1 text-xs font-bold text-white">
              {Math.round(featuredDeal.max_discount_percent)}% OFF
            </span>
          </div>
          <div className="flex flex-col gap-3">
            <span className="text-xs font-semibold uppercase tracking-wide text-accent">Best Offer Right Now</span>
            <h2 className="text-2xl font-semibold text-ink sm:text-3xl">{featuredDeal.name}</h2>
            <span className="text-lg font-semibold text-ink">{formatInr(featuredDeal.min_price)}</span>
            <Link
              href={`/products/${featuredDeal.slug}`}
              className="mt-2 inline-block w-fit rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink"
            >
              View Details
            </Link>
          </div>
        </section>
      )}

      {/* ---------- New arrivals — real categories and real newest products ---------- */}
      <section className="flex flex-col gap-5">
        <div className="text-center">
          <h2 className="text-xl font-semibold text-ink sm:text-2xl">New Arrivals</h2>
          <p className="mt-1 text-sm text-ink-soft">Fresh this week, from Kovilpatti to your doorstep.</p>
        </div>
        {topCategories.length > 0 && (
          <nav className="flex flex-wrap justify-center gap-2" aria-label="Categories">
            <Link href="/products" className="rounded-full border border-accent bg-accent px-3 py-1 text-sm text-accent-ink">
              All
            </Link>
            {topCategories.map((category) => (
              <Link
                key={category.id}
                href={`/products?category_id=${category.id}`}
                className="rounded-full border border-line px-3 py-1 text-sm text-ink-soft hover:border-accent"
              >
                {category.name}
              </Link>
            ))}
          </nav>
        )}
        {newArrivals.items.length === 0 ? (
          <p className="py-8 text-center text-sm text-ink-soft">New arrivals are on their way — check back soon.</p>
        ) : (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {newArrivals.items.map((product) => (
              <ProductCard key={product.id} product={product} />
            ))}
          </div>
        )}
        <Link
          href="/products"
          className="mx-auto rounded-md border border-line px-6 py-2.5 text-sm font-semibold text-ink hover:border-accent"
        >
          View Full Collection
        </Link>
      </section>

      {/* ---------- Story banner — general, true-by-construction heritage copy ---------- */}
      <section className="grid overflow-hidden rounded-lg bg-ink sm:grid-cols-2">
        <div className="hidden bg-gradient-to-br from-accent/40 to-ink sm:block" />
        <div className="flex flex-col gap-3 p-8 sm:p-10">
          <span className="text-xs font-semibold uppercase tracking-wide text-accent">Our Story</span>
          <h2 className="text-xl font-semibold text-white sm:text-2xl">Woven in Kovilpatti, worn everywhere.</h2>
          <p className="max-w-sm text-sm text-white/70">
            Every saree, kurta, and everyday piece we sell is sourced directly from weaver and tailoring families
            around Kovilpatti — no middlemen between the workshop and you.
          </p>
        </div>
      </section>

      {/* ---------- Sign in for updates — real, functional CTA (no anonymous opt-in endpoint exists) ---------- */}
      <section className="flex flex-col items-center gap-3 rounded-lg bg-warn-soft px-6 py-10 text-center">
        <h2 className="text-lg font-semibold text-ink sm:text-xl">Get New Collections First</h2>
        <p className="max-w-sm text-sm text-ink-soft">
          Sign in and turn on WhatsApp updates from your account to hear about new arrivals and sales first.
        </p>
        <Link href="/login" className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">
          Sign In
        </Link>
      </section>
    </div>
  );
}
