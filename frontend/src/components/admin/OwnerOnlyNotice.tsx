import Link from "next/link";

/** Shown instead of an owner-only page when a staff (non-owner) account lands
 * on it. The API refuses those requests regardless (`require_owner`); this is
 * the human side of that — a clear explanation and a way forward, rather than
 * a page of "Insufficient role for this action" errors and stuck spinners. */
export function OwnerOnlyNotice({ section }: { section: string }) {
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-4 rounded-xl border border-line bg-surface px-6 py-12 text-center">
      <span className="flex h-12 w-12 items-center justify-center rounded-full bg-bg text-ink-soft" aria-hidden="true">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
          <rect x="4" y="11" width="16" height="10" rx="2" />
          <path d="M8 11V7a4 4 0 0 1 8 0v4" />
        </svg>
      </span>
      <div className="flex flex-col gap-1.5">
        <h2 className="font-serif text-xl font-semibold text-ink">{section} is for the store owner</h2>
        <p className="text-sm text-ink-soft">
          Your staff account can handle orders, returns, catalogue, reviews and content. Ask the owner if you need
          access to this section.
        </p>
      </div>
      <div className="flex flex-wrap justify-center gap-2">
        <Link href="/admin" className="rounded-md bg-accent px-4 py-2 text-sm font-medium text-accent-ink hover:opacity-90">
          Back to dashboard
        </Link>
        <Link href="/admin/orders" className="rounded-md border border-line px-4 py-2 text-sm text-ink hover:bg-bg">
          Go to orders
        </Link>
      </div>
    </div>
  );
}
