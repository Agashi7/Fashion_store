import type { Metadata } from "next";
import Link from "next/link";
import { CategorySidebar } from "@/components/shop/CategorySidebar";
import { FacetFilterList } from "@/components/shop/FacetFilterList";
import { Pagination } from "@/components/shop/Pagination";
import { FiltersDisclosure } from "@/components/shop/FiltersDisclosure";
import { PriceRangeFilter } from "@/components/shop/PriceRangeFilter";
import { ProductCard } from "@/components/shop/ProductCard";
import { SortSelect } from "@/components/shop/SortSelect";
import { getT } from "@/lib/i18n/server";
import { buildHref, buildToggleHref } from "@/lib/shop/plp-params";
import { STANDARD_SIZES } from "@/lib/shop/sizes";
import {
  getCategoryTree,
  getProductFacets,
  listProducts,
  searchProducts,
  type CategoryTreeNode,
  type SortOption,
} from "@/lib/api/catalog";

const PAGE_SIZE = 24;
const SORT_OPTIONS: SortOption[] = ["newest", "price_asc", "price_desc", "discount_desc", "popularity"];

function toBool(value: string | undefined): boolean {
  return value === "true" || value === "1";
}

interface PlpSearchParams {
  q?: string;
  category_id?: string;
  sort?: string;
  offset?: string;
  in_stock_only?: string;
  on_discount_only?: string;
  size?: string;
  color?: string;
  fabric?: string;
  min_price?: string;
  max_price?: string;
}

function findCategoryName(nodes: CategoryTreeNode[], id: string): string | null {
  for (const node of nodes) {
    if (node.id === id) return node.name;
    const found = node.children ? findCategoryName(node.children, id) : null;
    if (found) return found;
  }
  return null;
}

/** Only the bare listing and a single category are worth indexing. Search
 * results, sort orders, facet filters and later pages are near-duplicates
 * of those, so they are `noindex, follow` (crawlers still reach products
 * through them). */
export async function generateMetadata({ searchParams }: { searchParams: Promise<PlpSearchParams> }): Promise<Metadata> {
  const params = await searchParams;
  const { lang, t } = await getT();
  const { category_id: categoryId, ...rest } = params;
  const hasVariant = Object.values(rest).some((value) => value !== undefined && value !== "");

  if (params.q?.trim()) {
    return { title: t("plp.title_search", { query: params.q.trim().slice(0, 60) }), robots: { index: false, follow: true } };
  }
  let title = t("plp.title_all");
  let canonical = "/products";
  if (categoryId) {
    let name: string | null = null;
    try {
      name = findCategoryName(await getCategoryTree(lang), categoryId);
    } catch {
      // Title garnish only; the page itself reports a backend outage.
    }
    if (name) title = name;
    canonical = `/products?category_id=${encodeURIComponent(categoryId)}`;
  }
  return {
    title,
    alternates: { canonical },
    robots: hasVariant ? { index: false, follow: true } : undefined,
  };
}

export default async function ProductsPage({ searchParams }: { searchParams: Promise<PlpSearchParams> }) {
  const params = await searchParams;
  const { lang, t } = await getT();
  const query = params.q?.trim();
  const offset = Number(params.offset ?? "0") || 0;
  const sort: SortOption = SORT_OPTIONS.includes(params.sort as SortOption) ? (params.sort as SortOption) : "newest";
  const inStockOnly = toBool(params.in_stock_only);
  const onDiscountOnly = toBool(params.on_discount_only);
  const minPrice = params.min_price ? Number(params.min_price) : undefined;
  const maxPrice = params.max_price ? Number(params.max_price) : undefined;

  const categories = await getCategoryTree(lang);

  // Search (Module 1.5) uses a distinct backend endpoint/response shape
  // (results + suggested_categories, no pagination, no facets) rather
  // than the PLP's filtered/sorted/paginated/faceted one — see
  // lib/api/catalog.ts. The sidebar's filters have nothing to act on
  // here, so search gets its own simpler, full-width layout.
  if (query) {
    const results = await searchProducts(query, lang);
    const suggestedCategories = results.suggested_categories ?? [];
    return (
      <div className="flex flex-col gap-6">
        <h1 className="text-lg font-medium text-ink">
          {results.results.length > 0
            ? t("plp.search_results", { count: results.results.length, query })
            : t("plp.search_none", { query })}
        </h1>
        {results.results.length === 0 && suggestedCategories.length > 0 && (
          <div className="flex flex-col gap-2 text-sm text-ink-soft">
            <span>{t("plp.try_category")}</span>
            <div className="flex flex-wrap gap-2">
              {suggestedCategories.map((c) => (
                <Link key={c.id} href={`/products?category_id=${c.id}`} className="rounded-full border border-line px-3 py-1 hover:border-accent">
                  {c.name}
                </Link>
              ))}
            </div>
          </div>
        )}
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          {results.results.map((product) => (
            <ProductCard key={product.id} product={product} />
          ))}
        </div>
      </div>
    );
  }

  const facetFilters = {
    categoryId: params.category_id,
    size: params.size,
    color: params.color,
    fabric: params.fabric,
    minPrice,
    maxPrice,
    inStockOnly,
    onDiscountOnly,
  };

  const [{ items, total, limit }, facets] = await Promise.all([
    listProducts({ ...facetFilters, sort, limit: PAGE_SIZE, offset, lang }),
    getProductFacets(facetFilters),
  ]);

  // The current query string, as a URLSearchParams — every filter link
  // and the pagination links are built from this, so nothing already
  // selected is lost when another filter is added.
  const currentParams = new URLSearchParams();
  if (params.category_id) currentParams.set("category_id", params.category_id);
  if (params.sort) currentParams.set("sort", params.sort);
  if (params.in_stock_only) currentParams.set("in_stock_only", params.in_stock_only);
  if (params.on_discount_only) currentParams.set("on_discount_only", params.on_discount_only);
  if (params.size) currentParams.set("size", params.size);
  if (params.color) currentParams.set("color", params.color);
  if (params.fabric) currentParams.set("fabric", params.fabric);
  if (params.min_price) currentParams.set("min_price", params.min_price);
  if (params.max_price) currentParams.set("max_price", params.max_price);

  // Hidden inputs for the price form — every filter except price itself,
  // which the form's own visible inputs already carry.
  const priceFormHiddenParams: [string, string][] = [...currentParams.entries()].filter(
    ([key]) => key !== "min_price" && key !== "max_price",
  );

  // Everything the shopper has narrowed by (sort and paging are not filters).
  const activeFilterCount = ["category_id", "in_stock_only", "on_discount_only", "size", "color", "fabric"].filter(
    (key) => params[key as keyof typeof params],
  ).length + (params.min_price || params.max_price ? 1 : 0);

  return (
    <div className="grid gap-6 lg:grid-cols-[220px_1fr] lg:gap-8">
      <FiltersDisclosure
        activeCount={activeFilterCount}
        label={t("plp.filters")}
        activeLabel={t("plp.filters_active", { count: activeFilterCount })}
        hideLabel={t("plp.hide_filters")}
      >
        <CategorySidebar categories={categories} activeCategoryId={params.category_id} currentParams={currentParams} />

        <PriceRangeFilter minPrice={params.min_price} maxPrice={params.max_price} hiddenParams={priceFormHiddenParams} />

        <FacetFilterList
          title={t("plp.size")}
          options={STANDARD_SIZES.map((size) => ({
            value: size,
            href: buildToggleHref(currentParams, "size", size, params.size === size),
            isActive: params.size === size,
          }))}
        />

        <FacetFilterList
          title={t("plp.fabric")}
          options={facets.fabrics.map((f) => ({
            value: f.value,
            count: f.count,
            href: buildToggleHref(currentParams, "fabric", f.value, params.fabric === f.value),
            isActive: params.fabric === f.value,
          }))}
        />

        <FacetFilterList
          title={t("plp.colour")}
          options={facets.colors.map((c) => ({
            value: c.value,
            count: c.count,
            href: buildToggleHref(currentParams, "color", c.value, params.color === c.value),
            isActive: params.color === c.value,
          }))}
        />

        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold text-ink">{t("plp.availability")}</h3>
          <div className="flex flex-col gap-1">
            <Link
              href={buildHref(currentParams, { in_stock_only: inStockOnly ? undefined : "true", offset: undefined })}
              aria-current={inStockOnly ? "true" : undefined}
              className={`flex items-center gap-2 rounded px-2 py-1 text-sm ${inStockOnly ? "font-medium text-accent" : "text-ink-soft hover:text-ink"}`}
            >
              <span aria-hidden="true" className={`h-3.5 w-3.5 shrink-0 rounded-sm border ${inStockOnly ? "border-accent bg-accent" : "border-line"}`} />
              {t("plp.in_stock_only")}
            </Link>
            <Link
              href={buildHref(currentParams, { on_discount_only: onDiscountOnly ? undefined : "true", offset: undefined })}
              aria-current={onDiscountOnly ? "true" : undefined}
              className={`flex items-center gap-2 rounded px-2 py-1 text-sm ${onDiscountOnly ? "font-medium text-accent" : "text-ink-soft hover:text-ink"}`}
            >
              <span aria-hidden="true" className={`h-3.5 w-3.5 shrink-0 rounded-sm border ${onDiscountOnly ? "border-accent bg-accent" : "border-line"}`} />
              {t("plp.on_discount")}
            </Link>
          </div>
        </div>
      </FiltersDisclosure>

      <div className="flex flex-col gap-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="font-serif text-xl font-semibold text-ink">{t("plp.products")}</h1>
            <p className="text-sm text-ink-soft">
              {total === 0 ? t("plp.no_results") : t("plp.showing", { from: offset + 1, to: Math.min(offset + limit, total), total })}
            </p>
          </div>
          <SortSelect current={sort} />
        </div>

        {items.length === 0 ? (
          <p className="py-12 text-center text-sm text-ink-soft">
            {t("plp.no_match")}
          </p>
        ) : (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
            {items.map((product) => (
              <ProductCard key={product.id} product={product} />
            ))}
          </div>
        )}

        <Pagination total={total} limit={limit} offset={offset} buildHref={(page) => buildHref(currentParams, { offset: String((page - 1) * limit) })} />
      </div>
    </div>
  );
}
