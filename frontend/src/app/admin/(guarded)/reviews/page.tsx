"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { Thumb } from "@/components/admin/Thumb";
import { listReviews, moderateReview } from "@/lib/api/admin-reviews";
import type { Review, ReviewStatus } from "@/lib/api/admin-reviews";
import { listAdminProducts } from "@/lib/api/admin-catalog";
import type { ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

// Design reference: a user-provided screenshot of a "Front" admin
// template's "Manage reviews" screen — a rating-summary card (average +
// star-count breakdown) above 2 tabs (Published/Pending), a checkbox +
// row-kebab table, and a client-side CSV export. Our backend's real 3rd
// review status (rejected) has no home in that 2-tab shape, so a
// "Rejected" tab was added — the same kind of call already made for
// Orders' extra "Processing" tab beyond its own reference screenshot,
// this time confirmed explicitly with the user rather than carried over
// by default.
type StatusTab = "published" | "pending" | "rejected";
const STATUS_TABS: { key: StatusTab; label: string; status: ReviewStatus }[] = [
  { key: "published", label: "Published", status: "approved" },
  { key: "pending", label: "Pending", status: "pending" },
  { key: "rejected", label: "Rejected", status: "rejected" },
];
const STATUS_LABEL: Record<ReviewStatus, string> = { pending: "Pending", approved: "Published", rejected: "Rejected" };
const STATUS_STYLE: Record<ReviewStatus, string> = {
  pending: "bg-warn-soft text-warn",
  approved: "bg-good-soft text-good",
  rejected: "bg-danger/10 text-danger",
};
const FIT_LABEL: Record<string, string> = { runs_small: "Runs small", true_to_size: "True to size", runs_large: "Runs large" };
const PAGE_SIZE = 10;
const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

// The screenshot's reviewer avatar is a real photo — the backend never
// stored one for customers (no avatar upload path exists), so a
// deterministic colored-initial circle stands in rather than a
// fabricated photo.
const AVATAR_PALETTE = ["bg-accent/15 text-accent", "bg-good-soft text-good", "bg-warn-soft text-warn", "bg-danger/10 text-danger"];
function avatarStyle(seed: string): string {
  let hash = 0;
  for (const ch of seed) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return AVATAR_PALETTE[hash % AVATAR_PALETTE.length];
}
function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts[1]?.[0] ?? "")).toUpperCase() || "?";
}

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

type Summary = { count: number; average: number | null; breakdown: number[]; newThisWeek: number };

export default function ReviewsPage() {
  const [statusTab, setStatusTab] = useState<StatusTab>("published");
  const [ratingFilter, setRatingFilter] = useState<number | "">("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const [reviews, setReviews] = useState<Review[] | null>(null);
  // ReviewOut carries product_id but not product name/image — reused
  // from the admin catalog list (F7) rather than adding new fields.
  const [productsById, setProductsById] = useState<Record<string, ProductAdmin>>({});
  // The "this week" cutoff below needs a "now" — captured once per real
  // fetch, here, rather than called as Date.now() inside the summary
  // memo during render (impure: react-hooks/purity rejects that).
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [reviewRows, products] = await Promise.all([listReviews(), listAdminProducts()]);
    setReviews(reviewRows);
    setProductsById(Object.fromEntries(products.map((p) => [p.id, p])));
    setFetchedAt(Date.now());
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // logistics page for why. `load()` stays for reuse from row actions.
  // Always fetches every status (not just the active tab) — the summary
  // card and tab badges below need real totals across all of them, and
  // status filtering happens client-side so switching tabs doesn't need
  // a re-fetch.
  useEffect(() => {
    Promise.all([listReviews(), listAdminProducts()])
      .then(([reviewRows, products]) => {
        setReviews(reviewRows);
        setProductsById(Object.fromEntries(products.map((p) => [p.id, p])));
        setFetchedAt(Date.now());
      })
      .catch((err) => setError(errorMessage(err)));
  }, []);

  // The summary card mirrors the reference's own "reputation" framing —
  // average/breakdown/"of N reviews" describe published reviews only,
  // the ones a real shopper would ever see, not the whole moderation
  // queue.
  const summary = useMemo<Summary | null>(() => {
    if (!reviews || fetchedAt == null) return null;
    const approved = reviews.filter((r) => r.status === "approved");
    const average = approved.length > 0 ? approved.reduce((sum, r) => sum + r.rating, 0) / approved.length : null;
    const breakdown = [5, 4, 3, 2, 1].map((star) => approved.filter((r) => r.rating === star).length);
    const newThisWeek = approved.filter((r) => fetchedAt - new Date(r.created_at).getTime() < WEEK_MS).length;
    return { count: approved.length, average, breakdown, newThisWeek };
  }, [reviews, fetchedAt]);

  const tabCounts = useMemo<Record<StatusTab, number> | null>(() => {
    if (!reviews) return null;
    return {
      published: reviews.filter((r) => r.status === "approved").length,
      pending: reviews.filter((r) => r.status === "pending").length,
      rejected: reviews.filter((r) => r.status === "rejected").length,
    };
  }, [reviews]);

  const rows = useMemo(() => {
    if (!reviews) return null;
    const activeStatus = STATUS_TABS.find((t) => t.key === statusTab)!.status;
    let filtered = reviews.filter((r) => r.status === activeStatus);
    if (ratingFilter !== "") filtered = filtered.filter((r) => r.rating === ratingFilter);
    const q = search.trim().toLowerCase();
    if (q) {
      filtered = filtered.filter((r) => {
        const product = productsById[r.product_id];
        return (
          (product?.name ?? "").toLowerCase().includes(q) ||
          r.customer_name.toLowerCase().includes(q) ||
          r.review_text.toLowerCase().includes(q)
        );
      });
    }
    return filtered;
  }, [reviews, statusTab, ratingFilter, search, productsById]);

  // A new tab/filter/search invalidates the current page — adjusted
  // here, at render time (same pattern as the Customers page's own
  // search-reset).
  const pageSignature = `${statusTab}|${ratingFilter}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];
  const pageRowIds = pageRows.map((r) => r.id);
  const allOnPageSelected = pageRowIds.length > 0 && pageRowIds.every((id) => selectedIds.has(id));

  function toggleRow(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function toggleAllOnPage() {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allOnPageSelected) pageRowIds.forEach((id) => next.delete(id));
      else pageRowIds.forEach((id) => next.add(id));
      return next;
    });
  }

  // Exports whatever's checked, or — with nothing checked — every row
  // currently matching the active tab/filters/search (not just this
  // page). Same client-side pattern as the Orders page's own CSV export;
  // no backend export endpoint exists for reviews.
  function handleExport() {
    if (!rows || rows.length === 0) return;
    const exportRows = selectedIds.size > 0 ? rows.filter((r) => selectedIds.has(r.id)) : rows;
    const header = ["Review ID", "Product", "Reviewer", "Rating", "Review", "Status", "Date"];
    const csvRows = exportRows.map((r) => [
      r.id,
      productsById[r.product_id]?.name ?? r.product_id,
      r.customer_name,
      String(r.rating),
      r.review_text,
      r.status,
      new Date(r.created_at).toISOString().slice(0, 10),
    ]);
    const csv = [header, ...csvRows].map((row) => row.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `reviews-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Reviews" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <SummaryCard summary={summary} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 rounded-md border border-line bg-surface p-1">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setStatusTab(tab.key)}
              className={`flex items-center gap-1.5 rounded px-3 py-1.5 text-xs font-medium ${
                statusTab === tab.key ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
              }`}
            >
              {tab.label}
              {tabCounts && tab.key !== "published" && (
                <span className={`rounded-full px-1.5 py-0.5 text-[10px] ${statusTab === tab.key ? "bg-accent-ink/20" : "bg-line"}`}>
                  {tabCounts[tab.key]}
                </span>
              )}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search reviews…"
            className="w-56 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
          />
          <select
            value={ratingFilter}
            onChange={(e) => setRatingFilter(e.target.value === "" ? "" : Number(e.target.value))}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
            aria-label="Filter by rating"
          >
            <option value="">All ratings</option>
            {[5, 4, 3, 2, 1].map((star) => (
              <option key={star} value={star}>
                {star} star
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={handleExport}
            disabled={!rows || rows.length === 0}
            className="flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent disabled:opacity-40"
          >
            <DownloadIcon />
            {selectedIds.size > 0 ? `Export (${selectedIds.size})` : "Export"}
          </button>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No reviews match this filter.</p>}

      {rows && rows.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per review reads better
              there (no select checkboxes on this smaller view). sm and
              up: the table, matching the reference screenshot. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {pageRows.map((review) => (
              <ReviewCard key={review.id} review={review} product={productsById[review.product_id]} onSaved={load} />
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[860px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <input type="checkbox" checked={allOnPageSelected} onChange={toggleAllOnPage} className="h-4 w-4 rounded border-line" />
                  </th>
                  <th className="px-4 py-3 font-medium">Product</th>
                  <th className="px-4 py-3 font-medium">Reviewer</th>
                  <th className="px-4 py-3 font-medium">Review</th>
                  <th className="px-4 py-3 font-medium">Date</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="w-10 px-4 py-3" />
                </tr>
              </thead>
              <tbody>
                {pageRows.map((review) => (
                  <ReviewTableRow
                    key={review.id}
                    review={review}
                    product={productsById[review.product_id]}
                    selected={selectedIds.has(review.id)}
                    onToggle={() => toggleRow(review.id)}
                    onSaved={load}
                  />
                ))}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function SummaryCard({ summary }: { summary: Summary | null }) {
  const maxCount = summary ? Math.max(1, ...summary.breakdown) : 1;
  return (
    <div className="flex flex-col gap-6 rounded-lg border border-line bg-surface p-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-center gap-4">
        <StarIcon className="h-9 w-9 shrink-0 text-warn" />
        <div>
          <div className="flex flex-wrap items-baseline gap-2">
            <span className="text-3xl font-semibold text-ink">{summary?.average != null ? summary.average.toFixed(2) : "—"}</span>
            <span className="text-sm text-ink-soft">
              — of {summary ? summary.count : "…"} review{summary?.count === 1 ? "" : "s"}
            </span>
            {summary && summary.newThisWeek > 0 && (
              <span className="rounded-full bg-good-soft px-2 py-0.5 text-xs font-medium text-good">+{summary.newThisWeek} this week</span>
            )}
          </div>
          <p className="text-xs text-ink-soft">Average rating across published reviews</p>
        </div>
      </div>
      <div className="flex flex-col gap-1.5 sm:w-72">
        {[5, 4, 3, 2, 1].map((star, i) => (
          <div key={star} className="flex items-center gap-2 text-xs text-ink-soft">
            <span className="w-10 shrink-0">{star} star</span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-line">
              <div
                className="h-full rounded-full bg-accent"
                style={{ width: summary ? `${(summary.breakdown[i] / maxCount) * 100}%` : "0%" }}
              />
            </div>
            <span className="w-4 shrink-0 text-right">{summary ? summary.breakdown[i] : ""}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function Stars({ rating }: { rating: number }) {
  return (
    <span className="text-warn" aria-label={`${rating} out of 5 stars`}>
      {"★".repeat(rating)}
      <span className="text-line">{"★".repeat(5 - rating)}</span>
    </span>
  );
}

function ReviewerCell({ review }: { review: Review }) {
  return (
    <div className="flex items-center gap-2">
      <span
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold ${avatarStyle(review.customer_id)}`}
      >
        {initials(review.customer_name)}
      </span>
      <span className="flex items-center gap-1 text-ink">
        {review.customer_name}
        <VerifiedIcon title="Verified purchase — this review is tied to a delivered order item" />
      </span>
    </div>
  );
}

function ReviewTableRow({
  review,
  product,
  selected,
  onToggle,
  onSaved,
}: {
  review: Review;
  product: ProductAdmin | undefined;
  selected: boolean;
  onToggle: () => void;
  onSaved: () => Promise<void>;
}) {
  return (
    <tr className={`border-b border-line last:border-0 ${selected ? "bg-accent/5" : ""}`}>
      <td className="px-4 py-3">
        <input type="checkbox" checked={selected} onChange={onToggle} className="h-4 w-4 rounded border-line" />
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center gap-3">
          <Thumb url={product?.images[0]?.url} alt={product?.name ?? "Product"} />
          <span className="text-ink">{product?.name ?? review.product_id}</span>
        </div>
      </td>
      <td className="px-4 py-3">
        <ReviewerCell review={review} />
      </td>
      <td className="max-w-xs px-4 py-3">
        <Stars rating={review.rating} />
        <p className="mt-0.5 line-clamp-2 text-xs text-ink-soft">{review.review_text}</p>
        {review.fit_feedback && <p className="text-[11px] text-ink-soft">{FIT_LABEL[review.fit_feedback]}</p>}
      </td>
      <td className="px-4 py-3 text-xs text-ink-soft">
        {new Date(review.created_at).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" })}
      </td>
      <td className="px-4 py-3">
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[review.status]}`}>
          {STATUS_LABEL[review.status]}
        </span>
      </td>
      <td className="px-4 py-3">
        <ReviewActionsMenu review={review} product={product} onSaved={onSaved} />
      </td>
    </tr>
  );
}

function ReviewCard({ review, product, onSaved }: { review: Review; product: ProductAdmin | undefined; onSaved: () => Promise<void> }) {
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-3">
          <Thumb url={product?.images[0]?.url} alt={product?.name ?? "Product"} />
          <div className="flex flex-col gap-1">
            <span className="text-ink">{product?.name ?? review.product_id}</span>
            <ReviewerCell review={review} />
          </div>
        </div>
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[review.status]}`}>
          {STATUS_LABEL[review.status]}
        </span>
      </div>
      <Stars rating={review.rating} />
      <p className="text-ink-soft">{review.review_text}</p>
      {review.fit_feedback && <p className="text-xs text-ink-soft">{FIT_LABEL[review.fit_feedback]}</p>}
      <div className="flex items-center justify-between gap-2 border-t border-line pt-2">
        <span className="text-xs text-ink-soft">
          {new Date(review.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
        </span>
        <ReviewActionsMenu review={review} product={product} onSaved={onSaved} />
      </div>
    </li>
  );
}

function ReviewActionsMenu({
  review,
  product,
  onSaved,
}: {
  review: Review;
  product: ProductAdmin | undefined;
  onSaved: () => Promise<void>;
}) {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleModerate(approve: boolean) {
    setBusy(true);
    setError(null);
    try {
      await moderateReview(review.id, approve);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not moderate this review."));
    } finally {
      setBusy(false);
      if (detailsRef.current) detailsRef.current.open = false;
    }
  }

  return (
    <details ref={detailsRef} className="relative">
      <summary className="flex h-7 w-7 cursor-pointer list-none items-center justify-center rounded-md text-ink-soft hover:bg-bg [&::-webkit-details-marker]:hidden">
        <MoreIcon />
      </summary>
      <div className="absolute right-0 z-20 mt-1 w-44 rounded-lg border border-line bg-surface py-1 text-sm shadow-lg">
        {review.status === "pending" && (
          <>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleModerate(true)}
              className="block w-full px-3 py-1.5 text-left text-ink hover:bg-bg disabled:opacity-50"
            >
              Approve
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => handleModerate(false)}
              className="block w-full px-3 py-1.5 text-left text-danger hover:bg-bg disabled:opacity-50"
            >
              Reject
            </button>
          </>
        )}
        {review.status === "approved" && (
          <button
            type="button"
            disabled={busy}
            onClick={() => handleModerate(false)}
            className="block w-full px-3 py-1.5 text-left text-danger hover:bg-bg disabled:opacity-50"
          >
            Unpublish
          </button>
        )}
        {review.status === "rejected" && (
          <button
            type="button"
            disabled={busy}
            onClick={() => handleModerate(true)}
            className="block w-full px-3 py-1.5 text-left text-ink hover:bg-bg disabled:opacity-50"
          >
            Publish
          </button>
        )}
        {product && (
          <Link href={`/admin/catalog/products/${product.id}`} className="block w-full px-3 py-1.5 text-left text-ink-soft hover:bg-bg">
            View product
          </Link>
        )}
      </div>
      {error && <p className="absolute right-0 mt-1 w-44 text-[10px] text-danger">{error}</p>}
    </details>
  );
}

function DownloadIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 3v12" />
      <path d="M7 10l5 5 5-5" />
      <path d="M4 21h16" />
    </svg>
  );
}

function MoreIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
      <circle cx="12" cy="5" r="1.6" />
      <circle cx="12" cy="12" r="1.6" />
      <circle cx="12" cy="19" r="1.6" />
    </svg>
  );
}

function StarIcon({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 24 24" fill="currentColor" className={className}>
      <path d="M12 2l3.09 6.26L22 9.27l-5 4.87L18.18 21 12 17.77 5.82 21 7 14.14l-5-4.87 6.91-1.01L12 2z" />
    </svg>
  );
}

function VerifiedIcon({ title }: { title: string }) {
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" className="shrink-0 text-accent" role="img" aria-label={title}>
      <title>{title}</title>
      <path d="M12 2l2.4 1.6 2.8-.3 1 2.6 2.6 1-.3 2.8L22 12l-1.6 2.4.3 2.8-2.6 1-1 2.6-2.8-.3L12 22l-2.4-1.6-2.8.3-1-2.6-2.6-1 .3-2.8L2 12l1.6-2.4-.3-2.8 2.6-1 1-2.6 2.8.3L12 2z" />
      <path d="M9 12l2 2 4-4" stroke="white" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
