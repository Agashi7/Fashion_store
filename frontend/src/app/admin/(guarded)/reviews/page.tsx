"use client";

import { useEffect, useState } from "react";
import { listReviews, moderateReview } from "@/lib/api/admin-reviews";
import type { Review, ReviewStatus } from "@/lib/api/admin-reviews";
import { listAdminProducts } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

const STATUS_LABEL: Record<ReviewStatus, string> = { pending: "Pending", approved: "Approved", rejected: "Rejected" };
const STATUS_OPTIONS: ReviewStatus[] = ["pending", "approved", "rejected"];
const FIT_LABEL: Record<string, string> = { runs_small: "Runs small", true_to_size: "True to size", runs_large: "Runs large" };

export default function ReviewsPage() {
  const [status, setStatus] = useState<ReviewStatus | "">("pending");
  const [reviews, setReviews] = useState<Review[] | null>(null);
  // ReviewOut carries product_id but not product_name — reused from the
  // admin catalog list (F7) rather than adding a new field for it.
  const [productNames, setProductNames] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [reviewRows, products] = await Promise.all([listReviews(status || undefined), listAdminProducts()]);
    setReviews(reviewRows);
    setProductNames(Object.fromEntries(products.map((p) => [p.id, p.name])));
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // logistics page for why. `load()` stays for reuse from row actions.
  useEffect(() => {
    Promise.all([listReviews(status || undefined), listAdminProducts()])
      .then(([reviewRows, products]) => {
        setReviews(reviewRows);
        setProductNames(Object.fromEntries(products.map((p) => [p.id, p.name])));
      })
      .catch((err) => setError(errorMessage(err)));
  }, [status]);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Review Moderation</h1>

      <select value={status} onChange={(e) => setStatus(e.target.value as ReviewStatus | "")} className="max-w-xs rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
        <option value="">All statuses</option>
        {STATUS_OPTIONS.map((s) => (
          <option key={s} value={s}>
            {STATUS_LABEL[s]}
          </option>
        ))}
      </select>

      {error && <p className="text-sm text-danger">{error}</p>}
      {reviews === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {reviews?.length === 0 && <p className="text-sm text-ink-soft">No reviews match this filter.</p>}

      <ul className="flex flex-col gap-3">
        {reviews?.map((review) => (
          <ReviewRow key={review.id} review={review} productName={productNames[review.product_id]} onSaved={load} />
        ))}
      </ul>
    </div>
  );
}

function ReviewRow({ review, productName, onSaved }: { review: Review; productName: string | undefined; onSaved: () => Promise<void> }) {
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-ink">{productName ?? review.product_id}</span>
          <span className="text-xs text-ink-soft">
            {review.customer_name} · {"★".repeat(review.rating)}
            {"☆".repeat(5 - review.rating)}
          </span>
        </div>
        <span className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-soft">{STATUS_LABEL[review.status]}</span>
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
