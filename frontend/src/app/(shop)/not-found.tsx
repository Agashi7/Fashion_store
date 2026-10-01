import Link from "next/link";

// Rendered inside the shop layout, so the header, search and footer stay.
export default function ShopNotFound() {
  return (
    <div className="flex flex-col items-center gap-4 py-16 text-center">
      <p className="text-sm font-semibold uppercase tracking-wide text-accent">404</p>
      <h1 className="font-serif text-3xl font-semibold text-ink">We couldn&apos;t find that</h1>
      <p className="text-sm text-ink-soft">It may have been removed, or the link may be wrong.</p>
      <div className="flex gap-3">
        <Link href="/products" className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">
          Browse the shop
        </Link>
        <Link href="/" className="rounded-md border border-line px-5 py-2.5 text-sm text-ink hover:border-accent">
          Home
        </Link>
      </div>
    </div>
  );
}
