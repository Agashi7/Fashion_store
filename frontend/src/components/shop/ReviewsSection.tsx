import Image from "next/image";
import type { ProductReviews } from "@/lib/api/catalog";

const FIT_LABELS: Record<"runs_small_percent" | "true_to_size_percent" | "runs_large_percent", string> = {
  runs_small_percent: "Runs small",
  true_to_size_percent: "True to size",
  runs_large_percent: "Runs large",
};

const REVIEW_DATE = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });

/** The F14 design's reviews block: a rating-summary panel beside the
 * review list.
 *
 * Three things the design shows are deliberately absent here, because
 * nothing in WP15 can back them: a per-star histogram (the reviews
 * endpoint returns an average and a count, never a breakdown), rating
 * filters / "most helpful" sorting, and helpful-vote buttons (there is
 * no vote table or endpoint). Inventing a histogram from the handful of
 * published reviews on the page would misreport the product's real
 * rating distribution, so the summary panel carries what is actually
 * measured instead — average, count, and the fit split. */
export function ReviewsSection({ reviews }: { reviews: ProductReviews }) {
  const fit = reviews.fit_feedback;
  const hasFit = Boolean(fit && fit.total_responses > 0);
  // Nothing measured yet — an empty bordered "Not rated yet" panel beside
  // the "no reviews" copy would just be the same absence stated twice.
  const hasSummary = reviews.average_rating !== null || hasFit;

  return (
    <section className="flex flex-col gap-6 border-t border-line pt-10" id="reviews">
      <h2 className="font-serif text-2xl font-semibold text-ink">Customer Reviews</h2>

      <div className={`grid gap-6 ${hasSummary ? "lg:grid-cols-[minmax(0,280px)_1fr]" : ""}`}>
        {hasSummary && (
          <aside className="flex h-fit flex-col gap-4 rounded-xl border border-line bg-surface p-5">
            {reviews.average_rating !== null && (
              <div className="flex flex-col gap-1">
                <div className="flex items-end gap-2">
                  <span className="text-4xl font-semibold leading-none text-ink">
                    {reviews.average_rating.toFixed(1)}
                  </span>
                  <span className="pb-1 text-sm text-ink-soft">out of 5</span>
                </div>
                <Stars rating={reviews.average_rating} />
                <span className="text-xs text-ink-soft">
                  Based on {reviews.review_count} review{reviews.review_count === 1 ? "" : "s"}
                </span>
              </div>
            )}

            {fit && hasFit && (
              <div className={`flex flex-col gap-2 ${reviews.average_rating !== null ? "border-t border-line pt-4" : ""}`}>
                <span className="text-xs font-medium text-ink-soft">
                  Fit, from {fit.total_responses} verified buyer{fit.total_responses === 1 ? "" : "s"}
                </span>
                {/* Semantic color, not brand color — true-to-size is the
                    reassuring result (good/green); the two deviations get warn
                    (amber) and a neutral ink-soft, not the accent hue, per this
                    app's own color-usage rule (accent is for brand/interactive
                    elements, not data categories). */}
                <div className="flex h-2 overflow-hidden rounded-full">
                  <div className="bg-warn" style={{ flexBasis: `${fit.runs_small_percent}%` }} />
                  <div className="bg-good" style={{ flexBasis: `${fit.true_to_size_percent}%` }} />
                  <div className="bg-ink-soft" style={{ flexBasis: `${fit.runs_large_percent}%` }} />
                </div>
                <div className="flex flex-col gap-1 text-xs text-ink-soft">
                  {(Object.keys(FIT_LABELS) as (keyof typeof FIT_LABELS)[]).map((key) => (
                    <span key={key}>
                      {FIT_LABELS[key]} · {fit[key].toFixed(0)}%
                    </span>
                  ))}
                </div>
              </div>
            )}
          </aside>
        )}

        {reviews.reviews.length === 0 ? (
          <p className="text-sm text-ink-soft">
            No reviews yet — be the first to review this after your order is delivered.
          </p>
        ) : (
          <ul className="flex flex-col gap-4">
            {reviews.reviews.map((review) => (
              <li key={review.id} className="rounded-xl border border-line bg-surface p-5">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <Avatar name={review.customer_name} />
                  <span className="text-sm font-semibold text-ink">{review.customer_name}</span>
                  <Stars rating={review.rating} />
                  <span className="ml-auto text-xs text-ink-soft">
                    {REVIEW_DATE.format(new Date(review.created_at))}
                  </span>
                </div>
                <p className="mt-2.5 text-sm leading-relaxed text-ink-soft">{review.review_text}</p>
                {review.photo_url && (
                  <div className="relative mt-3 h-24 w-24 overflow-hidden rounded-lg border border-line">
                    <Image src={review.photo_url} alt="" fill sizes="96px" className="object-cover" />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

/** Rounds to the nearest whole star for the glyph row; the exact average
 * is always printed alongside it, so the rounding never stands alone as
 * the rating. */
function Stars({ rating }: { rating: number }) {
  const filled = Math.round(rating);
  return (
    <span className="text-sm text-accent" aria-label={`${rating.toFixed(1)} out of 5`}>
      {"★".repeat(filled)}
      <span className="text-line">{"★".repeat(5 - filled)}</span>
    </span>
  );
}

/** The design shows a photo beside each reviewer. Nothing in the backend
 * can supply one — the `Customer` model has no profile-picture column and
 * `ReviewOut` exposes only a name (its `photo_url` is a photo of the
 * product, not of the person). A stock face or a generated portrait would
 * be inventing an identity for a real customer, so the avatar is their
 * own initial instead: real data, rendered. The backend never sends an
 * empty name (reviews/service.py substitutes "Verified Buyer" for a
 * customer with none), so the blank fallback below is belt-and-braces
 * rather than a path this can currently reach. */
function Avatar({ name }: { name: string }) {
  const initial = name.trim().charAt(0).toUpperCase();
  return (
    <span
      aria-hidden="true"
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-accent text-sm font-semibold text-accent-ink"
    >
      {initial || "\u00b7"}
    </span>
  );
}
