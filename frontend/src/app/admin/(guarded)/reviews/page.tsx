"use client";

import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { Thumb } from "@/components/admin/Thumb";
import { listReviews, moderateReview } from "@/lib/api/admin-reviews";
import type { Review, ReviewStatus } from "@/lib/api/admin-reviews";
import { listAdminProducts } from "@/lib/api/admin-catalog";
import type { ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

const STATUS_LABEL: Record<ReviewStatus, string> = { pending: "Pending", approved: "Approved", rejected: "Rejected" };
// Same semantic-color convention as every other admin status pill.
const STATUS_STYLE: Record<ReviewStatus, string> = {
  pending: "border border-line text-ink-soft",
  approved: "bg-good-soft text-good",
  rejected: "bg-danger/10 text-danger",
};
const STATUS_TABS: (ReviewStatus | "all")[] = ["all", "pending", "approved", "rejected"];
const FIT_LABEL: Record<string, string> = { runs_small: "Runs small", true_to_size: "True to size", runs_large: "Runs large" };
const PAGE_SIZE = 10;

export default function ReviewsPage() {
  const [statusTab, setStatusTab] = useState<ReviewStatus | "all">("pending");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);

  const [reviews, setReviews] = useState<Review[] | null>(null);
  // ReviewOut carries product_id but not product name/image — reused
  // from the admin catalog list (F7) rather than adding new fields.
  const [productsById, setProductsById] = useState<Record<string, ProductAdmin>>({});
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [reviewRows, products] = await Promise.all([listReviews(), listAdminProducts()]);
    setReviews(reviewRows);
    setProductsById(Object.fromEntries(products.map((p) => [p.id, p])));
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // logistics page for why. `load()` stays for reuse from row actions.
  // Always fetches every status (not just the active tab) — the KPI row
  // below needs real totals across all of them, and status filtering
  // happens client-side so switching tabs doesn't need a re-fetch.
  useEffect(() => {
    Promise.all([listReviews(), listAdminProducts()])
      .then(([reviewRows, products]) => {
        setReviews(reviewRows);
        setProductsById(Object.fromEntries(products.map((p) => [p.id, p])));
      })
      .catch((err) => setError(errorMessage(err)));
  }, []);

  const kpis = useMemo(() => {
    if (!reviews) return null;
    const approved = reviews.filter((r) => r.status === "approved");
    const avgRating = approved.length > 0 ? approved.reduce((sum, r) => sum + r.rating, 0) / approved.length : null;
    return {
      total: reviews.length,
      pending: reviews.filter((r) => r.status === "pending").length,
      approved: approved.length,
      avgRating,
    };
  }, [reviews]);

  const rows = useMemo(() => {
    if (!reviews) return null;
    const statusFiltered = statusTab === "all" ? reviews : reviews.filter((r) => r.status === statusTab);
    const q = search.trim().toLowerCase();
    if (!q) return statusFiltered;
    return statusFiltered.filter((r) => {
      const product = productsById[r.product_id];
      return (
        (product?.name ?? "").toLowerCase().includes(q) ||
        r.customer_name.toLowerCase().includes(q) ||
        r.review_text.toLowerCase().includes(q)
      );
    });
  }, [reviews, statusTab, search, productsById]);

  // A new tab/search invalidates the current page — adjusted here, at
  // render time (same pattern as the Customers page's own search-reset).
  const pageSignature = `${statusTab}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  return (
    // No page-level <h1> — the admin topbar already shows "Reviews" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total reviews" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Pending" value={kpis ? String(kpis.pending) : "…"} />
        <StatCard label="Approved" value={kpis ? String(kpis.approved) : "…"} />
        <StatCard label="Avg. rating (approved)" value={kpis ? (kpis.avgRating != null ? `${kpis.avgRating.toFixed(1)} ★` : "—") : "…"} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 rounded-md border border-line bg-surface p-1">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusTab(tab)}
              className={`rounded px-3 py-1.5 text-xs font-medium ${
                statusTab === tab ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
              }`}
            >
              {tab === "all" ? "All" : STATUS_LABEL[tab]}
            </button>
          ))}
        </div>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by product, customer, or review text…"
          className="w-64 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
        />
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No reviews match this filter.</p>}

      {rows && rows.length > 0 && (
        <>
          <ul className="flex flex-col gap-3">
            {pageRows.map((review) => (
              <ReviewRow key={review.id} review={review} product={productsById[review.product_id]} onSaved={load} />
            ))}
          </ul>
          <div className="rounded-lg border border-line bg-surface">
            <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
          </div>
        </>
      )}
    </div>
  );
}

function ReviewRow({ review, product, onSaved }: { review: Review; product: ProductAdmin | undefined; onSaved: () => Promise<void> }) {
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleModerate(approve: boolean) {
    setBusy(approve ? "approve" : "reject");
    setError(null);
    try {
      await moderateReview(review.id, approve);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not moderate this review."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-3">
          <Thumb url={product?.images[0]?.url} alt={product?.name ?? "Product"} />
          <div className="flex flex-col gap-0.5">
            <span className="text-ink">{product?.name ?? review.product_id}</span>
            <span className="text-xs text-ink-soft">
              {review.customer_name} · {"★".repeat(review.rating)}
              {"☆".repeat(5 - review.rating)}
            </span>
          </div>
        </div>
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[review.status]}`}>
          {STATUS_LABEL[review.status]}
        </span>
      </div>

      <p className="text-ink-soft">{review.review_text}</p>

      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-soft">
        {review.fit_feedback && <span>{FIT_LABEL[review.fit_feedback]}</span>}
        <span>{new Date(review.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
        {review.photo_url && (
          <a href={review.photo_url} target="_blank" rel="noreferrer" className="text-accent underline">
            View photo
          </a>
        )}
      </div>

      {review.status === "pending" && (
        <div className="flex gap-2 border-t border-line pt-2">
          <button type="button" onClick={() => handleModerate(true)} disabled={busy !== null} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
            {busy === "approve" ? "Approving…" : "Approve"}
          </button>
          <button type="button" onClick={() => handleModerate(false)} disabled={busy !== null} className="rounded-md border border-danger px-3 py-1.5 text-xs font-medium text-danger disabled:opacity-50">
            {busy === "reject" ? "Rejecting…" : "Reject"}
          </button>
        </div>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}
