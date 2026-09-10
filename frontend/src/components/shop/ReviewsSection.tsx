import type { ProductReviews } from "@/lib/api/catalog";

const FIT_LABELS: Record<"runs_small_percent" | "true_to_size_percent" | "runs_large_percent", string> = {
  runs_small_percent: "Runs small",
  true_to_size_percent: "True to size",
  runs_large_percent: "Runs large",
};

export function ReviewsSection({ reviews }: { reviews: ProductReviews }) {
  return (
    <section className="flex flex-col gap-5 border-t border-line pt-6" id="reviews">
      <div className="flex items-center gap-3">
        <h2 className="text-lg font-medium text-ink">Customer reviews</h2>
        {reviews.average_rating !== null && (
          <span className="text-sm text-ink-soft">
            {reviews.average_rating.toFixed(1)} ★ · {reviews.review_count} review{reviews.review_count === 1 ? "" : "s"}
          </span>
        )}
      </div>

      {reviews.fit_feedback && reviews.fit_feedback.total_responses > 0 && (
        <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
          <span className="text-xs font-medium text-ink-soft">
            Fit, from {reviews.fit_feedback.total_responses} verified buyer{reviews.fit_feedback.total_responses === 1 ? "" : "s"}
          </span>
          {/* Semantic color, not brand color — true-to-size is the
              reassuring result (good/green); the two deviations get warn
              (amber) and a neutral ink-soft, not the accent hue, per this
              app's own color-usage rule (accent is for brand/interactive
              elements, not data categories). */}
          <div className="flex h-2 overflow-hidden rounded-full">
            <div className="bg-warn" style={{ flexBasis: `${reviews.fit_feedback.runs_small_percent}%` }} />
            <div className="bg-good" style={{ flexBasis: `${reviews.fit_feedback.true_to_size_percent}%` }} />
            <div className="bg-ink-soft" style={{ flexBasis: `${reviews.fit_feedback.runs_large_percent}%` }} />
          </div>
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-soft">
            {(Object.keys(FIT_LABELS) as (keyof typeof FIT_LABELS)[]).map((key) => (
              <span key={key}>
                {FIT_LABELS[key]} · {reviews.fit_feedback![key].toFixed(0)}%
              </span>
            ))}
          </div>
        </div>
      )}

      {reviews.reviews.length === 0 ? (
        <p className="text-sm text-ink-soft">No reviews yet — be the first to review this after your order is delivered.</p>
      ) : (
        <ul className="flex flex-col gap-4">
          {reviews.reviews.map((review) => (
            <li key={review.id} className="rounded-lg border border-line bg-surface p-4">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium text-ink">{review.customer_name}</span>
                <span className="text-xs text-ink-soft">{"★".repeat(review.rating)}{"☆".repeat(5 - review.rating)}</span>
              </div>
              <p className="mt-2 text-sm text-ink-soft">{review.review_text}</p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
