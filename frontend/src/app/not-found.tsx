import type { Metadata } from "next";
import Link from "next/link";
import { NOINDEX } from "@/lib/site";

export const metadata: Metadata = { title: "Page not found", robots: NOINDEX };

export default function RootNotFound() {
  return (
    <main className="mx-auto flex min-h-[60vh] w-full max-w-xl flex-col items-center justify-center gap-4 px-4 text-center">
      <p className="text-sm font-semibold uppercase tracking-wide text-accent">404</p>
      <h1 className="font-serif text-3xl font-semibold text-ink">We couldn&apos;t find that page</h1>
      <p className="text-sm text-ink-soft">The link may be old, or the page may have moved.</p>
      <Link href="/" className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">
        Back to the shop
      </Link>
    </main>
  );
}
