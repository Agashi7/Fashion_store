import Link from "next/link";
import type { ReactNode } from "react";
import { getT } from "@/lib/i18n/server";

/** Numbered pages (design's "1 2 3 … 10") rather than the old Prev/Next —
 * `total`/`limit`/`offset` are all real values `ProductListOut` already
 * returns, so the page count itself is exact, not estimated. Collapses
 * with an ellipsis once there are more than a handful of pages so this
 * never turns into a wall of numbers on a large catalog. */
export async function Pagination({
  total,
  limit,
  offset,
  buildHref,
}: {
  total: number;
  limit: number;
  offset: number;
  buildHref: (page: number) => string;
}) {
  const pageCount = Math.ceil(total / limit);
  if (pageCount <= 1) return null;
  const { t } = await getT();

  const current = Math.floor(offset / limit) + 1;
  const pages = pageNumbers(current, pageCount);

  return (
    <nav aria-label={t("common.pagination")} className="flex items-center justify-center gap-1 pt-4 text-sm">
      <PageLink page={current - 1} disabled={current === 1} buildHref={buildHref} label={t("common.prev_page")}>
        ‹
      </PageLink>
      {pages.map((page, index) =>
        page === null ? (
          <span key={`ellipsis-${index}`} className="px-2 text-ink-soft">
            …
          </span>
        ) : (
          <Link
            key={page}
            href={buildHref(page)}
            aria-current={page === current ? "page" : undefined}
            className={`min-w-8 rounded-md px-2.5 py-1.5 text-center ${
              page === current ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-line"
            }`}
          >
            {page}
          </Link>
        ),
      )}
      <PageLink page={current + 1} disabled={current === pageCount} buildHref={buildHref} label={t("common.next_page")}>
        ›
      </PageLink>
    </nav>
  );
}

function PageLink({
  page,
  disabled,
  buildHref,
  label,
  children,
}: {
  page: number;
  disabled: boolean;
  buildHref: (page: number) => string;
  label: string;
  children: ReactNode;
}) {
  if (disabled) {
    return (
      <span aria-hidden="true" className="min-w-8 rounded-md px-2.5 py-1.5 text-center text-ink-soft/40">
        {children}
      </span>
    );
  }
  return (
    <Link href={buildHref(page)} aria-label={label} className="min-w-8 rounded-md px-2.5 py-1.5 text-center text-ink-soft hover:bg-line">
      {children}
    </Link>
  );
}

/** [1, 2, 3, null, 10] style list — always shows the first and last
 * page, the current page and its immediate neighbours, and collapses
 * everything else into a single ellipsis marker (`null`). */
function pageNumbers(current: number, pageCount: number): (number | null)[] {
  const pages = new Set<number>([1, pageCount, current, current - 1, current + 1]);
  const sorted = [...pages].filter((p) => p >= 1 && p <= pageCount).sort((a, b) => a - b);

  const result: (number | null)[] = [];
  for (let i = 0; i < sorted.length; i++) {
    if (i > 0 && sorted[i] - sorted[i - 1] > 1) result.push(null);
    result.push(sorted[i]);
  }
  return result;
}
