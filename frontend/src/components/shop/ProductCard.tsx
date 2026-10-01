import Link from "next/link";
import { ImageWithFallback } from "@/components/ImageWithFallback";
import { formatInr } from "@/lib/format";
import { getT } from "@/lib/i18n/server";
import type { ProductListItem } from "@/lib/api/catalog";
import { QuickViewButton } from "./QuickViewButton";
import { WishlistHeartButton } from "./WishlistHeartButton";

export async function ProductCard({ product }: { product: ProductListItem }) {
  const { t } = await getT();
  const hasDiscount = product.max_discount_percent > 0;

  return (
    <Link
      href={`/products/${product.slug}`}
      className="group flex flex-col gap-2 rounded-lg border border-line bg-surface p-2 transition-colors hover:border-accent"
    >
      <div className="relative aspect-[3/4] w-full overflow-hidden rounded-md bg-line">
        {/* A dead image URL falls back to the same "No image yet" panel
            an absent one already showed (F40) — otherwise the card
            rendered a broken-image glyph with the product name beside
            it, which reads as a broken shop rather than a missing photo. */}
        <ImageWithFallback
          src={product.primary_image_url}
          alt={product.name}
          fill
          sizes="(min-width: 1024px) 23vw, (min-width: 640px) 45vw, 90vw"
          className="object-cover transition-transform group-hover:scale-[1.03]"
          fallback={<div className="flex h-full items-center justify-center text-xs text-ink-soft">{t("card.no_image")}</div>}
        />

        {!product.in_stock && (
          <div className="absolute inset-0 flex items-center justify-center bg-surface/80 text-xs font-semibold text-ink-soft">
            {t("card.out_of_stock")}
          </div>
        )}
        {hasDiscount && (
          <span className="absolute left-2 top-2 z-10 rounded bg-good-soft px-1.5 py-0.5 text-[11px] font-semibold text-good">
            {t("card.percent_off", { percent: Math.round(product.max_discount_percent) })}
          </span>
        )}
        {/* Both overlays act on the card without navigating to the PDP —
            each stops its own click from bubbling to this Link. Wishlist
            needs an actual variant to key its entry to (module 1.8), so
            it only renders when the product has one; quick view works
            off the slug alone, so it's unconditional. */}
        {product.default_variant_id && <WishlistHeartButton variantId={product.default_variant_id} />}
        <QuickViewButton slug={product.slug} />
      </div>
      <div className="flex flex-col gap-0.5 px-1 pb-1">
        <span className="line-clamp-2 text-sm text-ink">{product.name}</span>
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold text-ink">{formatInr(product.min_price)}</span>
          {hasDiscount && (
            <span className="text-xs font-medium text-good">{t("card.percent_off", { percent: Math.round(product.max_discount_percent) })}</span>
          )}
        </div>
      </div>
    </Link>
  );
}
