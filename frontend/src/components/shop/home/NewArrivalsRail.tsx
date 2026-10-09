import Link from "next/link";
import type { CategoryTreeNode, ProductListItem } from "@/lib/api/catalog";
import { formatInr } from "@/lib/format";
import type { TFunction } from "@/lib/i18n/translate";
import { Fabric, type FabricKind, type FabricTone } from "./Fabric";
import { ImageSlot } from "./ImageSlot";

const MAX_TABS = 4;
const FABRICS: [FabricKind, FabricTone][] = [
  ["saree", "teal"],
  ["check", "pale"],
  ["saree", "copper"],
  ["check", "indigo"],
  ["saree", "sage"],
  ["stripe", "ink"],
];

const TAB = "inline-flex min-h-11 items-center rounded-xl px-[1.125rem] text-sm font-medium transition-colors";

/** The newest products as a scroll-snap rail: the fourth tile is cut off by
 * the edge on purpose, which is all the cue a rail needs. The tabs are real
 * links to the filtered listing (the rail itself shows the newest across
 * everything, so "All" is the one that is on). */
export function NewArrivalsRail({
  products,
  categories,
  t,
}: {
  products: ProductListItem[];
  categories: CategoryTreeNode[];
  t: TFunction;
}) {
  return (
    <section className="home-reveal pt-24 sm:pt-32" aria-labelledby="home-new">
      <h2 id="home-new" className="font-display text-3xl font-semibold tracking-[-0.03em] text-ink text-balance sm:text-4xl">
        {t("home.new_arrivals")}
      </h2>
      <p className="mt-3 max-w-[44ch] text-ink-soft">{t("home.new_arrivals_sub")}</p>

      <nav className="mb-8 mt-7 flex flex-wrap gap-1.5" aria-label={t("nav.shop_by_category")}>
        <Link href="/products" aria-current="page" className={`${TAB} bg-ink text-bg`}>
          {t("home.all")}
        </Link>
        {categories.slice(0, MAX_TABS).map((category) => (
          <Link
            key={category.id}
            href={`/products?category_id=${category.id}`}
            className={`${TAB} text-ink-soft ring-1 ring-inset ring-line hover:bg-surface`}
          >
            {category.name}
          </Link>
        ))}
      </nav>

      {products.length === 0 ? (
        <p className="py-8 text-sm text-ink-soft">{t("home.new_arrivals_empty")}</p>
      ) : (
        <ul className="home-rail -mr-4 flex snap-x snap-mandatory gap-5 overflow-x-auto pb-4 pr-4">
          {products.map((product, i) => {
            const [kind, tone] = FABRICS[i % FABRICS.length];
            const hasDiscount = product.max_discount_percent > 0;
            return (
              <li key={product.id} className="w-60 shrink-0 snap-start sm:w-72">
                <Link href={`/products/${product.slug}`} className="group block">
                  <ImageSlot
                    src={product.primary_image_url}
                    alt={product.name}
                    sizes="(min-width: 640px) 288px, 240px"
                    className="aspect-[4/5]"
                    fallback={<Fabric kind={kind} tone={tone} />}
                  />
                  <span className="mt-3.5 block line-clamp-2 font-medium text-ink">{product.name}</span>
                  <span className="mt-0.5 flex flex-wrap items-baseline gap-x-2.5">
                    <span className="font-semibold text-ink">{formatInr(product.min_price)}</span>
                    {hasDiscount && product.base_price > product.min_price && (
                      <s className="text-[15px] text-ink-soft">{formatInr(product.base_price)}</s>
                    )}
                    {hasDiscount && (
                      <span className="text-[15px] font-semibold text-accent">
                        {t("card.percent_off", { percent: Math.round(product.max_discount_percent) })}
                      </span>
                    )}
                  </span>
                  {!product.in_stock && <span className="block text-[13px] text-ink-soft">{t("card.out_of_stock")}</span>}
                </Link>
              </li>
            );
          })}
        </ul>
      )}

      <div className="mt-8">
        <Link
          href="/products"
          className="inline-flex min-h-12 items-center whitespace-nowrap rounded-xl px-7 text-base font-semibold text-ink ring-[1.5px] ring-inset ring-ink transition-[transform,background-color,color] hover:bg-ink hover:text-bg active:scale-[0.97]"
        >
          {t("home.view_collection")}
        </Link>
      </div>
    </section>
  );
}
