import { getProductReviews, type ProductListItem } from "@/lib/api/catalog";
import type { TFunction } from "@/lib/i18n/translate";

const TESTIMONIAL_COUNT = 3;
const REVIEW_SOURCE_PRODUCTS = 6;

export interface Testimonial {
  id: string;
  customerName: string;
  rating: number;
  text: string;
}

/** Real customer reviews, pulled from the products already on the page.
 *
 * The backend only exposes reviews per product (`GET /products/{slug}/
 * reviews`, Module 6.3), with no site-wide "top reviews" endpoint, so this
 * gathers the newest products' reviews and takes the highest-rated few. When
 * a young store has none, the caller drops the section entirely rather than
 * showing invented quotes: fabricated testimonials attributed to named
 * people would be a lie told to real shoppers. */
export async function collectTestimonials(products: ProductListItem[]): Promise<Testimonial[]> {
  const sources = products.slice(0, REVIEW_SOURCE_PRODUCTS);
  const results = await Promise.all(sources.map((product) => getProductReviews(product.slug).catch(() => null)));

  return results
    .flatMap((result) => result?.reviews ?? [])
    .filter((review) => review.review_text.trim().length > 0)
    .sort((a, b) => b.rating - a.rating || Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, TESTIMONIAL_COUNT)
    .map((review) => ({
      id: review.id,
      customerName: review.customer_name,
      rating: review.rating,
      text: review.review_text,
    }));
}

/** The best review is set large; the rest sit beside it, smaller. */
export function Testimonials({ reviews, t }: { reviews: Testimonial[]; t: TFunction }) {
  const [lead, ...rest] = reviews;
  return (
    <section className="home-reveal pt-24 sm:pt-32" aria-labelledby="home-reviews">
      <h2 id="home-reviews" className="mb-10 font-display text-3xl font-semibold tracking-[-0.03em] text-ink text-balance sm:text-4xl">
        {t("home.testimonials")}
      </h2>
      <div className="grid gap-x-12 gap-y-8 lg:grid-cols-12">
        <figure className={rest.length > 0 ? "lg:col-span-7" : "lg:col-span-9"}>
          <Stars rating={lead.rating} label={t("common.rating_out_of_5", { rating: lead.rating })} />
          <blockquote className="mt-4 line-clamp-4 font-display text-2xl font-medium leading-snug tracking-[-0.02em] text-ink sm:text-[1.75rem]">
            “{lead.text}”
          </blockquote>
          <figcaption className="mt-4 text-[15px] font-medium text-ink-soft">{lead.customerName}</figcaption>
        </figure>
        {rest.length > 0 && (
          <div className="flex flex-col gap-8 lg:col-span-5">
            {rest.map((review) => (
              <figure key={review.id} className="border-t border-line pt-6 first:border-t-0 first:pt-0">
                <Stars rating={review.rating} label={t("common.rating_out_of_5", { rating: review.rating })} />
                <blockquote className="mt-3 line-clamp-3 text-base leading-relaxed text-ink">“{review.text}”</blockquote>
                <figcaption className="mt-3 text-[15px] font-medium text-ink-soft">{review.customerName}</figcaption>
              </figure>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}

function Stars({ rating, label }: { rating: number; label: string }) {
  return (
    <div className="flex gap-0.5" role="img" aria-label={label}>
      {[1, 2, 3, 4, 5].map((step) => (
        <svg
          key={step}
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill={step <= rating ? "currentColor" : "none"}
          stroke="currentColor"
          strokeWidth="1.5"
          className="text-accent"
          aria-hidden="true"
        >
          <path d="M12 2l3 7h7l-5.5 4.5L18.5 21 12 16.5 5.5 21l2-7.5L2 9h7z" />
        </svg>
      ))}
    </div>
  );
}
