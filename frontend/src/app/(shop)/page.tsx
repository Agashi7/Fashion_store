import { ImageWithFallback } from "@/components/ImageWithFallback";
import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { Countdown } from "@/components/shop/Countdown";
import { ProductCard } from "@/components/shop/ProductCard";
import { listActiveBanners, type Banner } from "@/lib/api/banners";
import {
  getCategoryTree,
  getProductDetail,
  getProductReviews,
  listProducts,
  type CategoryTreeNode,
  type ProductListItem,
} from "@/lib/api/catalog";
import { getPublicPage } from "@/lib/api/cms";
import { formatInr } from "@/lib/format";
import { getT } from "@/lib/i18n/server";
import type { TFunction } from "@/lib/i18n/translate";

const NEW_ARRIVALS_COUNT = 6;
const MAX_CATEGORY_PILLS = 4;
const TESTIMONIAL_COUNT = 3;
const REVIEW_SOURCE_PRODUCTS = 6;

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
// max-w-6xl, so sections here only own their vertical rhythm. The craft
// strip is the one exception — it escapes with `.full-bleed` and brings
// its own inner container back.
const BAND_INNER = "mx-auto w-full max-w-6xl px-4";

/** Last instant of the current month, in the server's zone. The "Deal of
 * the Month" countdown runs to this and nothing else: the offer genuinely
 * is this month's best discount, so the month's own end is a real
 * deadline rather than invented urgency. */
function endOfMonthIso(): string {
  const now = new Date();
  return new Date(now.getFullYear(), now.getMonth() + 1, 1, 0, 0, 0, 0).toISOString();
}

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

  // The deal's blurb and the testimonials both need per-product calls the
  // list endpoints don't cover, so they run once the lists are known.
  const [dealDetail, testimonials] = await Promise.all([
    dealProduct ? getProductDetail(dealProduct.slug, lang).catch(() => null) : Promise.resolve(null),
    collectTestimonials(newArrivals.items),
  ]);

  return (
    <div className="flex flex-col">
      <Hero banners={banners} categories={categoryTree} t={t} />
      <CraftStrip t={t} />
      {dealProduct && (
        <DealOfTheMonth product={dealProduct} blurb={dealDetail?.description ?? null} t={t} />
      )}
      <NewArrivals products={newArrivals.items} categories={categoryTree} t={t} />
      <StoryBanner hasStoryPage={storyPage !== null} t={t} />
      <TrustBadges t={t} />
      {testimonials.length > 0 && <Testimonials reviews={testimonials} t={t} />}
      <WhatsAppSignup t={t} />
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* Hero                                                                */
/* ------------------------------------------------------------------ */

interface HeroPanel {
  key: string;
  caption: string;
  href: string;
  imageUrl: string | null;
}

/** The design's two flanking hero panels. Active banners fill them
 * first (an owner-run campaign is the point of the slot); when a store
 * has fewer than two, real top-level categories take the remaining
 * panels — using each category's own banner image when it has one, and
 * a tinted block when it doesn't. Nothing here is a stand-in for a
 * product photo the store hasn't uploaded; every panel links somewhere
 * real. */
function heroPanels(banners: Banner[], categories: CategoryTreeNode[]): HeroPanel[] {
  const fromBanners = banners.slice(0, 2).map((banner) => ({
    key: `banner-${banner.id}`,
    caption: banner.title,
    href: banner.link_url ?? "/products",
    imageUrl: banner.image_url,
  }));
  const fromCategories = categories.map((category) => ({
    key: `category-${category.id}`,
    caption: category.name,
    href: `/products?category_id=${category.id}`,
    imageUrl: category.banner_image_url,
  }));
  return [...fromBanners, ...fromCategories].slice(0, 2);
}

const PANEL_TINTS = ["from-accent to-[#7A331D]", "from-warn to-[#8C6B3B]"];

function Hero({ banners, categories, t }: { banners: Banner[]; categories: CategoryTreeNode[]; t: TFunction }) {
  const panels = heroPanels(banners, categories);
  const campaign = banners[0] ?? null;

  // The three-column hero only makes sense with two pictures to flank the
  // copy; with fewer, a half-empty row looks broken, so it adapts.
  const layout =
    panels.length >= 2 ? "sm:grid-cols-[1fr_1.15fr_1fr]" : panels.length === 1 ? "sm:grid-cols-[1.15fr_1fr]" : "";

  return (
    <section className="pt-4">
      <div className={`grid gap-4 ${layout}`}>
        {panels.length >= 2 && <HeroPanelCard panel={panels[0]} tint={PANEL_TINTS[0]} className="hidden sm:block" />}

        <div className={`flex flex-col items-center justify-center gap-4 px-2 py-10 text-center ${panels.length === 0 ? "sm:py-20" : "sm:py-0"}`}>
          <span className="text-xs font-semibold uppercase tracking-[0.2em] text-accent">
            {campaign ? t("home.featured") : t("home.location")}
          </span>
          <h1 className="font-serif text-5xl font-semibold leading-[1.02] text-ink sm:text-[3.5rem]">
            {campaign ? campaign.title : "Kovilpatti Silks"}
          </h1>
          <p className="max-w-[19rem] text-[15px] text-ink-soft">
            {t("home.hero_blurb")}
          </p>
          <Link
            href={campaign?.link_url ?? "/products"}
            className="rounded-lg bg-accent px-7 py-3.5 text-sm font-semibold text-accent-ink"
          >
            {campaign ? t("home.shop_collection") : t("home.shop_now")}
          </Link>
        </div>

        {panels.length === 1 && <HeroPanelCard panel={panels[0]} tint={PANEL_TINTS[0]} className="hidden sm:block" />}
        {panels.length >= 2 && <HeroPanelCard panel={panels[1]} tint={PANEL_TINTS[1]} className="hidden sm:block" />}
      </div>
    </section>
  );
}

function HeroPanelCard({ panel, tint, className = "" }: { panel: HeroPanel; tint: string; className?: string }) {
  return (
    <Link
      href={panel.href}
      className={`weave group relative h-[27.5rem] overflow-hidden rounded-xl bg-gradient-to-br ${tint} ${className}`}
    >
      {/* No fallback node: the panel's own gradient tint is the
          fallback, for a missing URL and now a dead one alike (F40). */}
      <ImageWithFallback
        src={panel.imageUrl}
        alt={panel.caption}
        fill
        sizes="(min-width: 640px) 30vw, 100vw"
        className="object-cover transition-transform duration-300 group-hover:scale-[1.03]"
      />
      <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/55 to-transparent p-4 text-[11px] tracking-wide text-white">
        {panel.caption}
      </span>
    </Link>
  );
}

/* ------------------------------------------------------------------ */
/* Craft strip                                                         */
/* ------------------------------------------------------------------ */

function craftClaims(t: TFunction): { icon: ReactNode; label: string }[] {
  return [
    { icon: shieldIcon(), label: t("home.claim_handwoven") },
    { icon: checkIcon(), label: t("home.claim_zari") },
    { icon: truckIcon(), label: t("home.claim_cod") },
    { icon: returnIcon(), label: t("home.claim_returns") },
  ];
}

function CraftStrip({ t }: { t: TFunction }) {
  return (
    <section className="full-bleed mt-10 border-y border-line bg-surface">
      <div className={`${BAND_INNER} grid grid-cols-2 gap-x-6 gap-y-4 py-5 lg:grid-cols-4`}>
        {craftClaims(t).map((claim) => (
          <div key={claim.label} className="flex items-center gap-2.5 lg:justify-center">
            <span className="text-accent">{claim.icon}</span>
            <span className="text-[13px] font-medium text-ink-soft">{claim.label}</span>
          </div>
        ))}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Deal of the month                                                   */
/* ------------------------------------------------------------------ */

function DealOfTheMonth({ product, blurb, t }: { product: ProductListItem; blurb: string | null; t: TFunction }) {
  return (
    <section className="py-14">
      <div className="grid items-center gap-14 sm:grid-cols-2">
        <div>
          <span className="text-xs font-semibold uppercase tracking-[0.2em] text-accent">{t("home.deal_of_month")}</span>
          <h2 className="mb-3 mt-2.5 font-serif text-4xl font-semibold text-ink">{product.name}</h2>
          {blurb && <p className="mb-6 max-w-[26rem] text-sm leading-relaxed text-ink-soft">{blurb}</p>}
          <div className="mb-6">
            <Countdown deadlineIso={endOfMonthIso()} />
          </div>
          <Link
            href={`/products/${product.slug}`}
            className="inline-block rounded-lg bg-accent px-6 py-3.5 text-sm font-semibold text-accent-ink"
          >
            {t("home.buy_now", { price: formatInr(product.min_price) })}
          </Link>
        </div>
        <div className="relative aspect-[4/3] overflow-hidden rounded-xl bg-gradient-to-br from-[#6E1B1B] to-accent">
          <ImageWithFallback
            src={product.primary_image_url}
            alt={product.name}
            fill
            sizes="(min-width: 640px) 50vw, 100vw"
            className="object-cover"
          />
          <span className="absolute left-4 top-4 rounded-full bg-danger px-3 py-1.5 text-xs font-bold text-white">
            {t("home.percent_off", { percent: Math.round(product.max_discount_percent) })}
          </span>
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* New arrivals                                                        */
/* ------------------------------------------------------------------ */

function NewArrivals({ products, categories, t }: { products: ProductListItem[]; categories: CategoryTreeNode[]; t: TFunction }) {
  return (
    <section className="py-16">
      <div className="mb-7 text-center">
        <h2 className="font-serif text-[2.125rem] font-semibold text-ink">{t("home.new_arrivals")}</h2>
        <p className="mt-2 text-sm text-ink-soft">{t("home.new_arrivals_sub")}</p>
      </div>

      <nav className="mb-7 flex flex-wrap justify-center gap-2" aria-label={t("nav.shop_by_category")}>
        <Link href="/products" className="rounded-full border border-accent bg-accent px-4 py-1.5 text-[13px] text-accent-ink">
          {t("home.all")}
        </Link>
        {categories.slice(0, MAX_CATEGORY_PILLS).map((category) => (
          <Link
            key={category.id}
            href={`/products?category_id=${category.id}`}
            className="rounded-full border border-line px-4 py-1.5 text-[13px] text-ink-soft hover:border-accent"
          >
            {category.name}
          </Link>
        ))}
      </nav>

      {products.length === 0 ? (
        <p className="py-8 text-center text-sm text-ink-soft">{t("home.new_arrivals_empty")}</p>
      ) : (
        <div className="grid grid-cols-2 gap-5 sm:grid-cols-3">
          {products.map((product) => (
            <ProductCard key={product.id} product={product} />
          ))}
        </div>
      )}

      <div className="mt-7 text-center">
        <Link
          href="/products"
          className="inline-block rounded-lg border border-line px-7 py-2.5 text-sm font-semibold text-ink hover:border-accent"
        >
          {t("home.view_collection")}
        </Link>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Story banner                                                        */
/* ------------------------------------------------------------------ */

function StoryBanner({ hasStoryPage, t }: { hasStoryPage: boolean; t: TFunction }) {
  return (
    <section>
      <div className="grid overflow-hidden rounded-2xl bg-panel-dark sm:grid-cols-2">
        <div aria-hidden="true" className="weave hidden min-h-[21.25rem] bg-gradient-to-br from-[#4A3B2A] to-[#2B2116] sm:block" />
        <div className="flex flex-col justify-center gap-4 p-8 sm:p-11">
          <span className="text-xs font-semibold uppercase tracking-[0.2em] text-accent-on-dark">{t("home.story_eyebrow")}</span>
          <h2 className="font-serif text-3xl font-semibold leading-tight text-white">
            {t("home.story_title_1")}
            <br />
            {t("home.story_title_2")}
          </h2>
          <p className="max-w-[24rem] text-sm leading-relaxed text-white/70">
            {t("home.story_body")}
          </p>
          {/* Only offered when the owner has actually published the page —
              a link to an unwritten policy page would 404. */}
          {hasStoryPage && (
            <Link href="/pages/about-us" className="mt-1.5 text-sm font-semibold text-white hover:underline">
              {t("home.read_story")}
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Trust badges                                                        */
/* ------------------------------------------------------------------ */

function trustBadges(t: TFunction): { icon: ReactNode; title: string; subtitle: string }[] {
  return [
    { icon: truckIcon(26), title: t("home.trust_delivery"), subtitle: t("home.trust_delivery_sub") },
    { icon: cashIcon(26), title: t("home.trust_cod"), subtitle: t("home.trust_cod_sub") },
    { icon: returnIcon(26), title: t("home.trust_returns"), subtitle: t("home.trust_returns_sub") },
    { icon: chatIcon(26), title: t("home.trust_support"), subtitle: t("home.trust_support_sub") },
  ];
}

function TrustBadges({ t }: { t: TFunction }) {
  return (
    <section className="py-16">
      <div className="grid grid-cols-2 gap-6 text-center sm:grid-cols-4">
        {trustBadges(t).map((badge) => (
          <div key={badge.title} className="flex flex-col items-center gap-2.5">
            <span className="text-accent">{badge.icon}</span>
            <div className="text-[13px] font-semibold text-ink">{badge.title}</div>
            <div className="text-xs text-ink-soft">{badge.subtitle}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Testimonials — real approved reviews only                           */
/* ------------------------------------------------------------------ */

interface Testimonial {
  id: string;
  customerName: string;
  rating: number;
  text: string;
}

/** Real customer reviews, pulled from the products already on the page.
 *
 * The backend only exposes reviews per product (`GET /products/{slug}/
 * reviews`, Module 6.3) — there is no site-wide "top reviews" endpoint —
 * so this gathers the newest products' reviews and takes the
 * highest-rated few. When a young store has none, the caller drops the
 * section entirely rather than showing invented quotes: fabricated
 * testimonials attributed to named people would be a lie told to real
 * shoppers, which is a different thing from placeholder copy in a mockup. */
async function collectTestimonials(products: ProductListItem[]): Promise<Testimonial[]> {
  const sources = products.slice(0, REVIEW_SOURCE_PRODUCTS);
  const results = await Promise.all(
    sources.map((product) => getProductReviews(product.slug).catch(() => null)),
  );

  return results
    .flatMap((result) => result?.reviews ?? [])
    .filter((review) => review.review_text.trim().length > 0)
    .sort((a, b) => b.rating - a.rating || Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, TESTIMONIAL_COUNT)
    .map((review) => ({
      id: review.id,
      customerName: review.customer_name,
      rating: review.rating,
      text: review.review_text,
    }));
}

function Testimonials({ reviews, t }: { reviews: Testimonial[]; t: TFunction }) {
  return (
    <section className="pb-16">
      <h2 className="mb-8 text-center font-serif text-[2rem] font-semibold text-ink">{t("home.testimonials")}</h2>
      <div className="grid gap-5 sm:grid-cols-3">
        {reviews.map((review) => (
          <figure key={review.id} className="rounded-xl border border-line bg-surface p-6">
            <Stars rating={review.rating} label={t("common.rating_out_of_5", { rating: review.rating })} />
            <blockquote className="mb-4 mt-3 text-sm leading-relaxed text-ink">“{review.text}”</blockquote>
            <figcaption className="text-[13px] font-semibold text-ink">{review.customerName}</figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}

function Stars({ rating, label }: { rating: number; label: string }) {
  return (
    <div className="flex gap-0.5" role="img" aria-label={label}>
      {[1, 2, 3, 4, 5].map((step) => (
        <svg
          key={step}
          width="14"
          height="14"
          viewBox="0 0 24 24"
          fill={step <= rating ? "currentColor" : "none"}
          stroke="currentColor"
          strokeWidth="1.5"
          className="text-accent"
          aria-hidden="true"
        >
          <path d="M12 2l3 7h7l-5.5 4.5L18.5 21 12 16.5 5.5 21l2-7.5L2 9h7z" />
        </svg>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* WhatsApp signup                                                     */
/* ------------------------------------------------------------------ */

/** A real entry point, not a decorative form: the phone number is handed
 * to /login, which starts the OTP flow already prefilled. Once signed in,
 * WhatsApp updates are the marketing-consent toggle on the account page
 * (F5). There is no public endpoint that would let an anonymous visitor
 * opt in directly, so this routes through the flow that genuinely exists. */
function WhatsAppSignup({ t }: { t: TFunction }) {
  return (
    <section className="pb-16">
      <div className="grid items-center overflow-hidden rounded-2xl bg-warn-soft sm:grid-cols-[1fr_1.3fr_1fr]">
        <div aria-hidden="true" className="weave hidden h-[17.5rem] bg-gradient-to-br from-warn to-[#8C6B3B] sm:block" />
        <div className="px-8 py-9 text-center">
          <h2 className="mb-2.5 font-serif text-[1.625rem] font-semibold text-ink">{t("home.signup_title")}</h2>
          <p className="mb-5 text-[13px] text-ink-soft">
            {t("home.signup_body")}
          </p>
          <form action="/login" className="mx-auto flex max-w-[21rem] gap-2">
            <input
              type="tel"
              name="phone"
              required
              pattern="[0-9]{10}"
              placeholder={t("home.signup_placeholder")}
              aria-label={t("home.signup_placeholder")}
              className="min-w-0 flex-1 rounded-lg border border-warn bg-surface px-3.5 py-2.5 text-[13px] text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
            />
            <button
              type="submit"
              className="rounded-lg bg-accent px-5 py-2.5 text-[13px] font-semibold text-accent-ink"
            >
              {t("home.signup_join")}
            </button>
          </form>
        </div>
        <div aria-hidden="true" className="weave hidden h-[17.5rem] bg-gradient-to-br from-[#8F2A22] to-[#6E1B1B] sm:block" />
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ */
/* Icons — stroke-based, drawn inline so they recolor with the theme    */
/* ------------------------------------------------------------------ */

function icon(size: number, children: ReactNode) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
      {children}
    </svg>
  );
}

function shieldIcon(size = 20) {
  return icon(size, <path d="M4 6l8-3 8 3v6c0 5-3.5 8.5-8 9-4.5-.5-8-4-8-9V6z" />);
}

function checkIcon(size = 20) {
  return icon(
    size,
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M8 12l2.5 2.5L16 9" />
    </>,
  );
}

function truckIcon(size = 20) {
  return icon(
    size,
    <>
      <rect x="1" y="7" width="14" height="9" rx="1.5" />
      <path d="M15 10h4l3 3.5V16h-7" />
      <circle cx="6" cy="18" r="1.7" />
      <circle cx="17" cy="18" r="1.7" />
    </>,
  );
}

function cashIcon(size = 20) {
  return icon(
    size,
    <>
      <rect x="2" y="6" width="20" height="12" rx="2" />
      <circle cx="12" cy="12" r="2.5" />
    </>,
  );
}

function returnIcon(size = 20) {
  return icon(
    size,
    <>
      <path d="M3 12a9 9 0 1 0 3-6.7" />
      <path d="M3 4v5h5" />
    </>,
  );
}

function chatIcon(size = 20) {
  return icon(size, <path d="M20 15a2 2 0 0 1-2 2H8l-4 4V5a2 2 0 0 1 2-2h12a2 2 0 0 1 2 2z" />);
}
