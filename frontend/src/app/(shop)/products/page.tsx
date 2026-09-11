import Link from "next/link";
import { CategoryChips } from "@/components/shop/CategoryChips";
import { ProductCard } from "@/components/shop/ProductCard";
import { SortSelect } from "@/components/shop/SortSelect";
import { getCategoryTree, listProducts, searchProducts, type SortOption } from "@/lib/api/catalog";

const PAGE_SIZE = 24;
const SORT_OPTIONS: SortOption[] = ["newest", "price_asc", "price_desc", "discount_desc", "popularity"];

function toBool(value: string | undefined): boolean {
  return value === "true" || value === "1";
}

function toggleParam(current: URLSearchParams, key: string): string {
  const next = new URLSearchParams(current);
  if (toBool(next.get(key) ?? undefined)) next.delete(key);
  else next.set(key, "true");
  next.delete("offset");
  return `/products?${next.toString()}`;
}

interface PlpSearchParams {
  q?: string;
  category_id?: string;
  sort?: string;
  offset?: string;
  in_stock_only?: string;
  on_discount_only?: string;
}

export default async function ProductsPage({ searchParams }: { searchParams: Promise<PlpSearchParams> }) {
  const params = await searchParams;
  const query = params.q?.trim();
  const offset = Number(params.offset ?? "0") || 0;
  const sort: SortOption = SORT_OPTIONS.includes(params.sort as SortOption) ? (params.sort as SortOption) : "newest";
  const inStockOnly = toBool(params.in_stock_only);
  const onDiscountOnly = toBool(params.on_discount_only);

  const categories = await getCategoryTree();

  // Search (Module 1.5) uses a distinct backend endpoint/response shape
  // (results + suggested_categories, no pagination) rather than the PLP's
  // filtered/sorted/paginated one — see lib/api/catalog.ts.
  if (query) {
    const results = await searchProducts(query);
    const suggestedCategories = results.suggested_categories ?? [];
    return (
      <div className="flex flex-col gap-6">
        <CategoryChips categories={categories} />
        <h1 className="text-lg font-medium text-ink">
          {results.results.length > 0
            ? `${results.results.length} results for "${query}"`
            : `No results for "${query}"`}
        </h1>
        {results.results.length === 0 && suggestedCategories.length > 0 && (
          <div className="flex flex-col gap-2 text-sm text-ink-soft">
            <span>Try browsing a category instead:</span>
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

  const { items, total } = await listProducts({
    categoryId: params.category_id,
    sort,
    inStockOnly,
    onDiscountOnly,
    limit: PAGE_SIZE,
    offset,
  });

  const currentParams = new URLSearchParams();
  if (params.category_id) currentParams.set("category_id", params.category_id);
  if (params.sort) currentParams.set("sort", params.sort);
  if (params.in_stock_only) currentParams.set("in_stock_only", params.in_stock_only);
  if (params.on_discount_only) currentParams.set("on_discount_only", params.on_discount_only);

  const hasNext = offset + PAGE_SIZE < total;
  const hasPrev = offset > 0;
  const nextParams = new URLSearchParams(currentParams);
  nextParams.set("offset", String(offset + PAGE_SIZE));
  const prevParams = new URLSearchParams(currentParams);
  prevParams.set("offset", String(Math.max(0, offset - PAGE_SIZE)));

  return (
    <div className="flex flex-col gap-6">
      <CategoryChips categories={categories} activeCategoryId={params.category_id} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-2">
          <Link
            href={toggleParam(currentParams, "in_stock_only")}
            className={`rounded-full border px-3 py-1 text-sm ${
              inStockOnly ? "border-accent bg-accent text-accent-ink" : "border-line text-ink-soft hover:border-accent"
            }`}
          >
            In stock only
          </Link>
          <Link
            href={toggleParam(currentParams, "on_discount_only")}
            className={`rounded-full border px-3 py-1 text-sm ${
              onDiscountOnly ? "border-accent bg-accent text-accent-ink" : "border-line text-ink-soft hover:border-accent"
            }`}
          >
            On discount
          </Link>
        </div>
        <SortSelect current={sort} />
      </div>

      {items.length === 0 ? (
        <p className="py-12 text-center text-sm text-ink-soft">
          No products here yet — the owner hasn&rsquo;t added anything to this view of the catalog.
        </p>
      ) : (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          {items.map((product) => (
            <ProductCard key={product.id} product={product} />
          ))}
        </div>
      )}

      {(hasPrev || hasNext) && (
        <div className="flex items-center justify-center gap-4 pt-4 text-sm">
          {hasPrev ? (
            <Link href={`/products?${prevParams.toString()}`} className="text-accent hover:underline">
              ← Previous
            </Link>
          ) : (
            <span className="text-ink-soft">← Previous</span>
          )}
          <span className="text-ink-soft">
            {offset + 1}–{Math.min(offset + PAGE_SIZE, total)} of {total}
          </span>
          {hasNext ? (
            <Link href={`/products?${nextParams.toString()}`} className="text-accent hover:underline">
              Next →
            </Link>
          ) : (
            <span className="text-ink-soft">Next →</span>
          )}
        </div>
      )}
    </div>
  );
}
