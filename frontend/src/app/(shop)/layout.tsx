import Link from "next/link";
import type { ReactNode } from "react";
import { CartLink } from "@/components/cart/CartLink";

export default function ShopLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
          <Link href="/" className="text-lg font-semibold text-ink">
            Kovilpatti Silks
          </Link>
          {/* Module 1.5 — a plain GET form to the PLP with `q` set: no
              client JS needed, and it composes with the PLP page's own
              searchParams-driven data fetching below. Targets /products
              (F12) since / is now the marketing home page, not the PLP. */}
          <form action="/products" className="flex flex-1 min-w-[180px] max-w-md items-center">
            <input
              type="search"
              name="q"
              placeholder="Search sarees, kurtas..."
              className="w-full rounded-md border border-line bg-bg px-3 py-1.5 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
            />
          </form>
          <CartLink />
        </div>
      </header>
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
      <footer className="border-t border-line px-4 py-6 text-center text-xs text-ink-soft">
        Kovilpatti Silks — Kovilpatti, Tamil Nadu
      </footer>
    </>
  );
}
