import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Gallery } from "@/components/shop/Gallery";
import { PurchasePanel } from "@/components/shop/PurchasePanel";
import { ReviewsSection } from "@/components/shop/ReviewsSection";
import { getProductDetail, getProductReviews } from "@/lib/api/catalog";
import { formatInr } from "@/lib/format";

interface PdpParams {
  slug: string;
}

interface PdpSearchParams {
  lang?: string;
}

function resolveLang(value: string | undefined): "en" | "ta" {
  return value === "ta" ? "ta" : "en";
}

async function loadProduct(slug: string, lang: "en" | "ta") {
  try {
    return await getProductDetail(slug, lang);
  } catch {
    return null;
  }
}

export async function generateMetadata({
  params,
  searchParams,
}: {
  params: Promise<PdpParams>;
  searchParams: Promise<PdpSearchParams>;
}): Promise<Metadata> {
  const { slug } = await params;
  const lang = resolveLang((await searchParams).lang);
  const product = await loadProduct(slug, lang);
  if (!product) return {};
  return {
    title: product.meta_title || product.name,
    description: product.meta_description || product.description || undefined,
  };
}

export default async function ProductPage({
  params,
  searchParams,
}: {
  params: Promise<PdpParams>;
  searchParams: Promise<PdpSearchParams>;
}) {
  const { slug } = await params;
  const lang = resolveLang((await searchParams).lang);

  const product = await loadProduct(slug, lang);
  if (!product) notFound();

  const reviews = await getProductReviews(slug);

  return (
    <div className="flex flex-col gap-10">
      <div className="grid gap-8 md:grid-cols-2">
        <Gallery images={product.images} alt={product.name} />

        <div className="flex flex-col gap-4">
          <div className="flex items-start justify-between gap-3">
            <h1 className="text-2xl font-semibold text-ink">{product.name}</h1>
            {/* EN/TA — Module 1.9. Plain links toggling the URL's `lang`
                param, which the backend uses to localize name/description
                server-side; no client state needed for this to work. */}
            <div className="flex shrink-0 gap-1 rounded-full border border-line p-0.5 text-xs font-medium">
              <Link
                href={`/products/${slug}`}
                className={`rounded-full px-2.5 py-1 ${lang === "en" ? "bg-accent text-accent-ink" : "text-ink-soft"}`}
              >
                EN
              </Link>
              <Link
                href={`/products/${slug}?lang=ta`}
                className={`rounded-full px-2.5 py-1 ${lang === "ta" ? "bg-accent text-accent-ink" : "text-ink-soft"}`}
              >
                TA
              </Link>
            </div>
          </div>

          {product.description && <p className="text-sm leading-relaxed text-ink-soft">{product.description}</p>}

          <PurchasePanel basePrice={product.base_price} variants={product.variants} />

          {(product.fabric || product.care_instructions) && (
            <dl className="flex flex-col gap-1 border-t border-line pt-4 text-sm">
              {product.fabric && (
                <div className="flex gap-2">
                  <dt className="font-medium text-ink-soft">Fabric</dt>
                  <dd className="text-ink">{product.fabric}</dd>
                </div>
              )}
              {product.care_instructions && (
                <div className="flex gap-2">
                  <dt className="font-medium text-ink-soft">Care</dt>
                  <dd className="text-ink">{product.care_instructions}</dd>
                </div>
              )}
            </dl>
          )}

          {product.estimated_delivery_days !== null && product.estimated_delivery_days !== undefined && (
            <p className="text-sm text-ink-soft">Estimated delivery: {product.estimated_delivery_days} days</p>
          )}
        </div>
      </div>

      {product.related_products.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-lg font-medium text-ink">You may also like</h2>
          <div className="flex gap-4 overflow-x-auto pb-2">
            {product.related_products.map((related) => (
              <Link key={related.id} href={`/products/${related.slug}`} className="flex w-36 shrink-0 flex-col gap-1.5">
                <div className="relative aspect-[3/4] w-full overflow-hidden rounded-md bg-line">
                  {related.primary_image_url && (
                    <Image src={related.primary_image_url} alt={related.name} fill sizes="144px" className="object-cover" />
                  )}
                </div>
                <span className="line-clamp-2 text-xs text-ink">{related.name}</span>
                <span className="text-xs font-semibold text-ink">{formatInr(related.min_price)}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <ReviewsSection reviews={reviews} />
    </div>
  );
}
