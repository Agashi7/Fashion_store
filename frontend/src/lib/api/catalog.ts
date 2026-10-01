/**
 * Server-side data fetching for the public catalog (Server Components
 * only — no auth, no client-side Axios instance). Plain `fetch` rather
 * than `customerApi`: Server Component data fetching is Next.js's own
 * caching idiom (`next.revalidate`), which Axios doesn't participate in.
 *
 * revalidate=60 matches the backend's own listing cache TTL
 * (LISTING_CACHE_TTL_SECONDS, app/core/cache.py) — no reason for the
 * frontend to hold a staler or fresher view of the catalog than the
 * backend itself serves.
 */
import type { ApiComponents } from "@/lib/api";

const API_BASE_URL = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"}/api/v1`;
const REVALIDATE_SECONDS = 60;

export type CategoryTreeNode = ApiComponents["schemas"]["CategoryTreeNode"];
export type ProductListItem = ApiComponents["schemas"]["ProductListItemOut"];
export type ProductListResult = ApiComponents["schemas"]["ProductListOut"];
export type ProductDetail = ApiComponents["schemas"]["ProductDetailOut"];
export type ProductReviews = ApiComponents["schemas"]["ProductReviewsOut"];
export type SearchResult = ApiComponents["schemas"]["SearchResultOut"];
export type SortOption = ApiComponents["schemas"]["SortOption"];
export type ProductFacets = ApiComponents["schemas"]["ProductFacetsOut"];

async function getJson<T>(path: string, searchParams?: Record<string, string | number | boolean | undefined>): Promise<T> {
  const url = new URL(`${API_BASE_URL}${path}`);
  if (searchParams) {
    for (const [key, value] of Object.entries(searchParams)) {
      if (value !== undefined && value !== "") url.searchParams.set(key, String(value));
    }
  }
  const res = await fetch(url, { next: { revalidate: REVALIDATE_SECONDS } });
  if (!res.ok) {
    throw new Error(`GET ${url.pathname} failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function getCategoryTree(lang: "en" | "ta" = "en"): Promise<CategoryTreeNode[]> {
  return getJson<CategoryTreeNode[]>("/categories/tree", { lang: lang === "ta" ? "ta" : undefined });
}

export interface ListProductsParams {
  categoryId?: string;
  size?: string;
  color?: string;
  fabric?: string;
  minPrice?: number;
  maxPrice?: number;
  inStockOnly?: boolean;
  onDiscountOnly?: boolean;
  sort?: SortOption;
  limit?: number;
  offset?: number;
  /** Tamil product names in the listing (the backend falls back to English per product). */
  lang?: "en" | "ta";
}

export function listProducts(params: ListProductsParams): Promise<ProductListResult> {
  return getJson<ProductListResult>("/products", {
    category_id: params.categoryId,
    size: params.size,
    color: params.color,
    fabric: params.fabric,
    min_price: params.minPrice,
    max_price: params.maxPrice,
    in_stock_only: params.inStockOnly,
    on_discount_only: params.onDiscountOnly,
    sort: params.sort,
    limit: params.limit,
    offset: params.offset,
    lang: params.lang === "ta" ? "ta" : undefined,
  });
}

export function searchProducts(query: string, lang: "en" | "ta" = "en"): Promise<SearchResult> {
  return getJson<SearchResult>("/search", { q: query, lang: lang === "ta" ? "ta" : undefined });
}

export interface ProductFacetsParams {
  categoryId?: string;
  size?: string;
  color?: string;
  fabric?: string;
  minPrice?: number;
  maxPrice?: number;
  inStockOnly?: boolean;
  onDiscountOnly?: boolean;
}

/** F15 sidebar — real distinct fabric/colour values with real product
 * counts (products/service.py::get_product_facets), not a guessed
 * checkbox list. Takes the same filter shape as `listProducts` minus
 * sort/pagination, so the counts stay honest as a shopper narrows by
 * category, price, or the other facet. */
export function getProductFacets(params: ProductFacetsParams): Promise<ProductFacets> {
  return getJson<ProductFacets>("/products/facets", {
    category_id: params.categoryId,
    size: params.size,
    color: params.color,
    fabric: params.fabric,
    min_price: params.minPrice,
    max_price: params.maxPrice,
    in_stock_only: params.inStockOnly,
    on_discount_only: params.onDiscountOnly,
  });
}

/** `lang` drives server-side localization of `name`/`description` on the
 * backend itself (products/service.py::localize_product_detail) — the
 * PLP has no such support (see catalog.ts's module docstring in
 * products/router.py), only the PDP does, so this is the one place a
 * `lang` param is ever sent to the catalog API. */
export function getProductDetail(slug: string, lang: "en" | "ta", pincode?: string): Promise<ProductDetail> {
  return getJson<ProductDetail>(`/products/${encodeURIComponent(slug)}`, { lang, pincode });
}

export function getProductReviews(slug: string): Promise<ProductReviews> {
  return getJson<ProductReviews>(`/products/${encodeURIComponent(slug)}/reviews`);
}
