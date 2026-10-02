import Link from "next/link";
import type { ReactNode } from "react";
import { CartLink } from "@/components/cart/CartLink";
import { AccountLink } from "@/components/shop/AccountLink";
import { VisitTracker } from "@/components/shop/VisitTracker";
import { LanguageSwitcher } from "@/components/shop/LanguageSwitcher";
import { getCategoryTree } from "@/lib/api/catalog";
import { listPublishedPageSlugs } from "@/lib/api/cms";
import { getT } from "@/lib/i18n/server";

const MAX_NAV_CATEGORIES = 5;

// `main` keeps the container every shop page has always inherited. The
// one home-page band that has to run edge to edge (the craft strip)
// escapes it with globals.css's `.full-bleed` instead, which is a far
// smaller blast radius than unwrapping `main` and re-wrapping every
// other route's several return paths.
/** The category strip is navigation garnish on a layout that wraps every
 * storefront page, so it must never be able to take one down. Two real
 * failure modes it would otherwise cause:
 *
 *  - `next build` prerenders the static shop pages (/cart, /login,
 *    /account/*), which runs this layout — a build on a machine with no
 *    backend reachable died on ECONNREFUSED before this catch existed.
 *  - At runtime, a catalog API blip would 500 the entire storefront
 *    rather than just dropping a row of links.
 *
 * Either way the right answer is the same: no strip this render, and the
 * next revalidation (60s, see catalog.ts) heals it. */
async function navCategoriesOrNone(lang: "en" | "ta") {
  try {
    return (await getCategoryTree(lang)).slice(0, MAX_NAV_CATEGORIES);
  } catch {
    return [];
  }
}

export default async function ShopLayout({ children }: { children: ReactNode }) {
  const { lang, t } = await getT();
  const [navCategories, pages] = await Promise.all([navCategoriesOrNone(lang), listPublishedPageSlugs()]);
  // Policy links appear only once the owner has written the page (F83).
  const pageLink = (slug: string, label: string) =>
    pages.has(slug) ? <FooterLink key={slug} href={`/pages/${slug}`}>{label}</FooterLink> : null;
  const companyLinks = [
    pageLink("about-us", t("footer.our_story")),
    pageLink("privacy-policy", t("footer.privacy")),
    pageLink("terms-of-service", t("footer.terms")),
  ].filter(Boolean);

  return (
    <>
      <VisitTracker />
      <a href="#main-content" className="skip-link">
        {t("common.skip_to_content")}
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
          <Link href="/" className="whitespace-nowrap font-serif text-lg font-semibold tracking-[0.01em] text-ink sm:text-xl">
            Kovilpatti Silks
          </Link>
          {/* Module 1.5 — a plain GET form to the PLP with `q` set: no
              client JS needed, and it composes with the PLP page's own
              searchParams-driven data fetching. Targets /products (F12)
              since / is the marketing home page. */}
          <form action="/products" className="relative order-3 flex w-full basis-full items-center sm:order-2 sm:w-auto sm:min-w-[180px] sm:max-w-md sm:flex-1 sm:basis-auto">
            <svg
              className="pointer-events-none absolute left-3 text-ink-soft"
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            >
              <circle cx="11" cy="11" r="7" />
              <line x1="21" y1="21" x2="16.65" y2="16.65" />
            </svg>
            <input
              type="search"
              name="q"
              placeholder={t("nav.search_placeholder")}
              aria-label={t("nav.search_placeholder")}
              className="w-full rounded-md border border-line bg-bg py-2 pl-9 pr-3 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
            />
          </form>
          <div className="order-2 ml-auto flex items-center gap-4 sm:order-3 sm:gap-5">
            <LanguageSwitcher />
            <AccountLink />
            <CartLink />
          </div>
        </div>

        {navCategories.length > 0 && (
          <div className="border-t border-line bg-bg">
            <nav
              className="mx-auto flex max-w-6xl items-center gap-7 overflow-x-auto px-4 py-2.5"
              aria-label={t("nav.shop_by_category")}
            >
              {navCategories.map((category) => (
                <Link
                  key={category.id}
                  href={`/products?category_id=${category.id}`}
                  className="whitespace-nowrap text-[13px] text-ink-soft hover:text-accent"
                >
                  {category.name}
                </Link>
              ))}
              {/* A real filter, not a decorative label — `on_discount_only`
                  is one of the PLP's own toggles. */}
              <Link
                href="/products?on_discount_only=true"
                className="ml-auto whitespace-nowrap text-[13px] font-semibold text-danger hover:underline"
              >
                {t("nav.on_sale")}
              </Link>
            </nav>
          </div>
        )}
      </header>

      <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 outline-none">{children}</main>

      <footer className="border-t border-line bg-surface">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 pb-7 pt-12 sm:grid-cols-2 lg:grid-cols-[1.3fr_1fr_1fr_1fr]">
          <div>
            <span className="font-serif text-lg font-semibold text-ink">Kovilpatti Silks</span>
            <p className="mt-3 max-w-[260px] text-[13px] leading-relaxed text-ink-soft">
              {t("footer.blurb")}
            </p>
          </div>
          <FooterColumn title={t("footer.shop")}>
            {navCategories.map((category) => (
              <FooterLink key={category.id} href={`/products?category_id=${category.id}`}>
                {category.name}
              </FooterLink>
            ))}
            <FooterLink href="/products?on_discount_only=true">{t("nav.on_sale")}</FooterLink>
          </FooterColumn>
          <FooterColumn title={t("footer.support")}>
            <FooterLink href="/account/orders">{t("footer.track_order")}</FooterLink>
            {pageLink("return-policy", t("footer.returns"))}
            {pageLink("shipping-policy", t("footer.shipping"))}
            <FooterLink href="/contact">{t("footer.contact")}</FooterLink>
          </FooterColumn>
          {companyLinks.length > 0 && <FooterColumn title={t("footer.company")}>{companyLinks}</FooterColumn>}
        </div>
        <div className="border-t border-line">
          <div className="mx-auto max-w-6xl px-4 py-4 text-center text-xs text-ink-soft">
            {t("footer.copyright")}
          </div>
        </div>
      </footer>
    </>
  );
}

function FooterColumn({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <div className="mb-3.5 text-xs font-semibold uppercase tracking-wide text-ink">{title}</div>
      <div className="flex flex-col gap-2.5">{children}</div>
    </div>
  );
}

function FooterLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link href={href} className="text-[13px] text-ink-soft hover:text-accent">
      {children}
    </Link>
  );
}
