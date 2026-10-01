"use client";

import Link from "next/link";

// Next 16 hands error boundaries `retry` (re-render the segment), not the
// older `reset`. The raw error message is never shown: it can carry backend
// URLs or internals. `error.digest` correlates with the server log.
export default function ShopError({ error, retry }: { error: Error & { digest?: string }; retry: () => void }) {
  return (
    <div role="alert" className="flex flex-col items-center gap-4 py-16 text-center">
      <h1 className="font-serif text-3xl font-semibold text-ink">Something went wrong</h1>
      <p className="max-w-md text-sm text-ink-soft">
        We couldn&apos;t load this page. Please try again — if it keeps happening, come back in a few minutes.
      </p>
      {error.digest && <p className="text-xs text-ink-soft">Reference: {error.digest}</p>}
      <div className="flex gap-3">
        <button type="button" onClick={() => retry()} className="rounded-md bg-accent px-5 py-2.5 text-sm font-semibold text-accent-ink">
          Try again
        </button>
        <Link href="/" className="rounded-md border border-line px-5 py-2.5 text-sm text-ink hover:border-accent">
          Home
        </Link>
      </div>
    </div>
  );
}
