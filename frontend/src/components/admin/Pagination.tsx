"use client";

/** Shared client-side pagination — first built for the Customers page
 * (F20), pulled out here once the Orders redesign (F23) needed the
 * identical prev/page-numbers/next control, plus a real "Showing X–Y of
 * Z" label (`totalItems`/`pageSize`, both optional — omit either to get
 * the original bare button row, unchanged). The label's numbers are
 * always the real current page's real slice of the real filtered count,
 * never a placeholder like a template's "Showing 1-09 of 220 entries". */
export function Pagination({
  page,
  totalPages,
  onChange,
  totalItems,
  pageSize,
}: {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
  totalItems?: number;
  pageSize?: number;
}) {
  // Current ± 2, plus first/last with an ellipsis between when they'd
  // otherwise be far from the visible range.
  const visible = new Set<number>();
  for (let p = Math.max(0, page - 2); p <= Math.min(totalPages - 1, page + 2); p++) visible.add(p);
  visible.add(0);
  visible.add(totalPages - 1);
  const pages = Array.from(visible).sort((a, b) => a - b);

  const showingLabel =
    totalItems != null && pageSize != null && totalItems > 0
      ? `Showing ${page * pageSize + 1}–${Math.min((page + 1) * pageSize, totalItems)} of ${totalItems}`
      : null;

  return (
    <div className="border-t border-line px-4 py-3">
      {showingLabel && <div className="mb-2 text-xs text-ink-soft">{showingLabel}</div>}
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => onChange(Math.max(0, page - 1))}
          disabled={page === 0}
          className="rounded-md border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-40"
        >
          ← Previous
        </button>
        <div className="flex items-center gap-1">
          {pages.map((p, i) => (
            <span key={p} className="flex items-center gap-1">
              {i > 0 && pages[i - 1] !== p - 1 && <span className="px-1 text-xs text-ink-soft">…</span>}
              <button
                type="button"
                onClick={() => onChange(p)}
                className={`h-7 w-7 rounded-md text-xs ${p === page ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-bg"}`}
              >
                {p + 1}
              </button>
            </span>
          ))}
        </div>
        <button
          type="button"
          onClick={() => onChange(Math.min(totalPages - 1, page + 1))}
          disabled={page >= totalPages - 1}
          className="rounded-md border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-40"
        >
          Next →
        </button>
      </div>
    </div>
  );
}
