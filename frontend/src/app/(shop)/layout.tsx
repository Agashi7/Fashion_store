import Link from "next/link";
import type { ReactNode } from "react";
import { CartLink } from "@/components/cart/CartLink";
import { AccountLink } from "@/components/shop/AccountLink";
import { VisitTracker } from "@/components/shop/VisitTracker";
import { getCategoryTree } from "@/lib/api/catalog";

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
async function navCategoriesOrNone() {
  try {
    return (await getCategoryTree()).slice(0, MAX_NAV_CATEGORIES);
  } catch {
    return [];
  }
}

export default async function ShopLayout({ children }: { children: ReactNode }) {
  const navCategories = await navCategoriesOrNone();

  return (
    <>
      <VisitTracker />
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
          <Link href="/" className="font-serif text-xl font-semibold tracking-[0.01em] text-ink">
            Kovilpatti Silks
          </Link>
          {/* Module 1.5 — a plain GET form to the PLP with `q` set: no
              client JS needed, and it composes with the PLP page's own
              searchParams-driven data fetching. Targets /products (F12)
              since / is the marketing home page. */}
          <form action="/products" className="relative flex min-w-[180px] max-w-md flex-1 items-center">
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
              placeholder="Search sarees, kurtas..."
              className="w-full rounded-md border border-line bg-bg py-2 pl-9 pr-3 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
            />
          </form>
          <div className="ml-auto flex items-center gap-5">
            <AccountLink />
            <CartLink />
          </div>
        </div>

        {navCategories.length > 0 && (
          <div className="border-t border-line bg-bg">
            <nav
              className="mx-auto flex max-w-6xl items-center gap-7 overflow-x-auto px-4 py-2.5"
              aria-label="Shop by category"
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
                On Sale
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
              Sarees, kurtas &amp; everyday wear direct from Kovilpatti, Tamil Nadu — sourced straight from weaver
              and tailoring families.
            </p>
          </div>
          <FooterColumn title="Shop">
            {navCategories.map((category) => (
              <FooterLink key={category.id} href={`/products?category_id=${category.id}`}>
                {category.name}
              </FooterLink>
            ))}
            <FooterLink href="/products?on_discount_only=true">On Sale</FooterLink>
          </FooterColumn>
          <FooterColumn title="Support">
            <FooterLink href="/account/orders">Track Your Order</FooterLink>
            <FooterLink href="/pages/return-policy">Returns &amp; Exchanges</FooterLink>
            <FooterLink href="/pages/shipping-policy">Shipping Policy</FooterLink>
            <FooterLink href="/contact">Contact Us</FooterLink>
          </FooterColumn>
          <FooterColumn title="Company">
            <FooterLink href="/pages/about-us">Our Story</FooterLink>
            <FooterLink href="/pages/privacy-policy">Privacy Policy</FooterLink>
            <FooterLink href="/pages/terms-of-service">Terms of Service</FooterLink>
          </FooterColumn>
        </div>
        <div className="border-t border-line">
          <div className="mx-auto max-w-6xl px-4 py-4 text-center text-xs text-ink-soft">
            © Kovilpatti Silks — Kovilpatti, Tamil Nadu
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
