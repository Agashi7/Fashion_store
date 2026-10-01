import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ExpandableText } from "@/components/shop/ExpandableText";
import { Gallery } from "@/components/shop/Gallery";
import { PurchasePanel } from "@/components/shop/PurchasePanel";
import { ReviewsSection } from "@/components/shop/ReviewsSection";
import { SizeChart } from "@/components/shop/SizeChart";
import { getCategoryTree, getProductDetail, getProductReviews } from "@/lib/api/catalog";
import type { CategoryTreeNode } from "@/lib/api/catalog";
import { formatInr } from "@/lib/format";
import { NOINDEX } from "@/lib/site";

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

/** `ProductDetailOut` carries only `category_id`, never the category's
 * name, so the breadcrumb's middle crumb has to come from the category
 * tree. It's garnish: if the tree call fails, or the id isn't in it, the
 * crumb is dropped rather than the page failing or showing a raw UUID. */
async function findCategory(categoryId: string): Promise<CategoryTreeNode | null> {
  let tree: CategoryTreeNode[];
  try {
    tree = await getCategoryTree();
  } catch {
    return null;
  }
  const walk = (nodes: CategoryTreeNode[]): CategoryTreeNode | null => {
    for (const node of nodes) {
      if (node.id === categoryId) return node;
      const found = node.children ? walk(node.children) : null;
      if (found) return found;
    }
    return null;
  };
  return walk(tree);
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
  if (!product) return { title: "Product not found", robots: NOINDEX };
  const title = product.meta_title || product.name;
  const description = product.meta_description || product.description || undefined;
  const image = product.images.find((i) => i.is_primary)?.url ?? product.images[0]?.url;
  return {
    title,
    description,
    // The language variant is the same product: one canonical URL.
    alternates: { canonical: `/products/${product.slug}` },
    openGraph: {
      type: "website",
      title,
      description,
      url: `/products/${product.slug}`,
      images: image ? [{ url: image }] : undefined,
    },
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

  const [reviews, category] = await Promise.all([getProductReviews(slug), findCategory(product.category_id)]);

  const hasDetails =
    Boolean(product.fabric) ||
    Boolean(product.care_instructions) ||
    (product.estimated_delivery_days !== null && product.estimated_delivery_days !== undefined);

  return (
    <div className="flex flex-col gap-12">
      <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-[13px] text-ink-soft">
        <Link href="/" className="hover:text-accent">
          Home
        </Link>
        <span aria-hidden="true">/</span>
        {category && (
          <>
            <Link href={`/products?category_id=${category.id}`} className="hover:text-accent">
              {category.name}
            </Link>
            <span aria-hidden="true">/</span>
          </>
        )}
        <span className="text-ink">{product.name}</span>
      </nav>

      <div className="grid gap-10 lg:grid-cols-2">
        <Gallery images={product.images} alt={product.name} />

        <div className="flex flex-col gap-5">
          <div className="flex items-start justify-between gap-3">
            <h1 className="font-serif text-3xl font-semibold leading-tight text-ink">{product.name}</h1>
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

          {reviews.average_rating !== null && (
            <Link href="#reviews" className="flex w-fit items-center gap-2 text-sm text-ink-soft hover:text-accent">
              <span className="text-accent">
                {"★".repeat(Math.round(reviews.average_rating))}
                <span className="text-line">{"★".repeat(5 - Math.round(reviews.average_rating))}</span>
              </span>
              <span>
                {reviews.average_rating.toFixed(1)} · {reviews.review_count} review
                {reviews.review_count === 1 ? "" : "s"}
              </span>
            </Link>
          )}

          {/* Price, variant pickers and cart all live inside PurchasePanel
              because they share one piece of client state (the selected
              variant). The description sits between price and pickers in
              the design, so it is handed down as a slot — rendered here on
              the server, positioned there. */}
          <PurchasePanel
            basePrice={product.base_price}
            variants={product.variants}
            description={product.description ? <ExpandableText text={product.description} /> : undefined}
          />

          <SizeChart cmJson={product.size_chart_cm_json} inJson={product.size_chart_in_json} />

          {hasDetails && (
            <dl className="flex flex-col gap-2.5 border-t border-line pt-4 text-sm">
              {product.fabric && <DetailRow term="Fabric" detail={product.fabric} />}
              {product.care_instructions && <DetailRow term="Care" detail={product.care_instructions} />}
              {product.estimated_delivery_days !== null && product.estimated_delivery_days !== undefined && (
                <DetailRow term="Delivery" detail={`Estimated ${product.estimated_delivery_days} days`} />
              )}
            </dl>
          )}
        </div>
      </div>

      {product.related_products.length > 0 && (
        <section className="flex flex-col gap-5 border-t border-line pt-10">
          <h2 className="font-serif text-2xl font-semibold text-ink">You may also like</h2>
          <div className="grid grid-cols-2 gap-5 sm:grid-cols-3 lg:grid-cols-4">
            {product.related_products.map((related) => (
              <Link key={related.id} href={`/products/${related.slug}`} className="group flex flex-col gap-2.5">
                <div className="relative aspect-[3/4] w-full overflow-hidden rounded-xl bg-line">
                  {related.primary_image_url && (
                    <Image
                      src={related.primary_image_url}
                      alt={related.name}
                      fill
                      sizes="(min-width: 1024px) 22vw, 45vw"
                      className="object-cover transition-transform duration-300 group-hover:scale-105"
                    />
                  )}
                </div>
                <span className="line-clamp-2 text-sm text-ink">{related.name}</span>
                <span className="text-sm font-semibold text-ink">{formatInr(related.min_price)}</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <ReviewsSection reviews={reviews} />
    </div>
  );
}

function DetailRow({ term, detail }: { term: string; detail: string }) {
  return (
    <div className="flex gap-3">
      <dt className="w-20 shrink-0 font-medium text-ink-soft">{term}</dt>
      <dd className="text-ink">{detail}</dd>
    </div>
  );
}
