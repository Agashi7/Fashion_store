/**
 * Catalog management — Module 9 (WP10). `require_any_staff` throughout:
 * unlike financial reports/settings, catalog upkeep is explicitly framed
 * as something built for non-technical staff (products/router.py's own
 * docstring), not carved out to owners only.
 */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Category = ApiComponents["schemas"]["CategoryOut"];
export type CategoryTree = ApiComponents["schemas"]["CategoryTreeNode"];
export type CategoryCreateInput = ApiComponents["schemas"]["CategoryCreateIn"];
export type CategoryUpdateInput = ApiComponents["schemas"]["CategoryUpdateIn"];
export type ProductAdmin = ApiComponents["schemas"]["ProductAdminOut"];
export type ProductCreateInput = ApiComponents["schemas"]["ProductCreateIn"];
export type ProductUpdateInput = ApiComponents["schemas"]["ProductUpdateIn"];
export type Variant = ApiComponents["schemas"]["VariantOut"];
export type VariantCreateInput = ApiComponents["schemas"]["VariantIn"];
export type VariantUpdateInput = ApiComponents["schemas"]["VariantUpdateIn"];
export type OutOfStockBehavior = ApiComponents["schemas"]["OutOfStockBehavior"];
export type ImportSummary = ApiComponents["schemas"]["ImportSummaryOut"];

export async function getCategoryTree(): Promise<CategoryTree[]> {
  const { data } = await staffApi.get<CategoryTree[]>("/categories/tree");
  return data;
}

/** Every category, active or not (F37). `/categories/tree` hardcodes
 * `is_active` at every level — right for the storefront, but it meant
 * a category deactivated from the admin Categories page vanished from
 * the only list that page could see, with no way left to re-enable it.
 * Use this anywhere staff need to *manage* categories; keep
 * `getCategoryTree()` for pickers that should only offer live ones. */
export async function getAdminCategoryTree(): Promise<CategoryTree[]> {
  const { data } = await staffApi.get<CategoryTree[]>("/categories/admin");
  return data;
}

/** Shared by every admin page that needs a flat, indent-depth-aware
 * list for a <select> or a nested list — `children` is optional in the
 * generated type (openapi-typescript doesn't know the recursive default
 * is always `[]` server-side). */
export function flattenCategoryTree(nodes: CategoryTree[], depth = 0): { node: CategoryTree; depth: number }[] {
  return nodes.flatMap((node) => [{ node, depth }, ...flattenCategoryTree(node.children ?? [], depth + 1)]);
}

export async function createCategory(input: CategoryCreateInput): Promise<Category> {
  const { data } = await staffApi.post<Category>("/categories", input);
  return data;
}

export async function updateCategory(categoryId: string, input: CategoryUpdateInput): Promise<Category> {
  const { data } = await staffApi.patch<Category>(`/categories/${categoryId}`, input);
  return data;
}

export interface AdminProductFilters {
  categoryId?: string;
  isActive?: boolean;
  q?: string;
  limit?: number;
  offset?: number;
}

export type ProductAdminPage = ApiComponents["schemas"]["ProductAdminListOut"];

// GET /products (the public PLP query) always excludes inactive
// products, so it can never be used to find one to re-activate —
// /products/admin exists for exactly that (see backend/app/modules/
// products/service.py::admin_list_products for the reasoning).
//
// F24 — the endpoint itself now returns items/total/limit/offset (real
// pagination info, not just a bare list capped at the default 50), but
// most callers here just want "every product" for a dropdown/lookup —
// this keeps returning a flat array (unwrapping `.items`) for them.
// listAdminProductsPage below is the pagination-aware version, for the
// one page (Catalog) that actually paginates.
export async function listAdminProducts(filters: AdminProductFilters = {}): Promise<ProductAdmin[]> {
  const page = await listAdminProductsPage(filters);
  return page.items;
}

export async function listAdminProductsPage(filters: AdminProductFilters = {}): Promise<ProductAdminPage> {
  const { data } = await staffApi.get<ProductAdminPage>("/products/admin", {
    params: {
      category_id: filters.categoryId,
      is_active: filters.isActive,
      q: filters.q,
      limit: filters.limit,
      offset: filters.offset,
    },
  });
  return data;
}

export async function getAdminProduct(productId: string): Promise<ProductAdmin> {
  const { data } = await staffApi.get<ProductAdmin>(`/products/admin/${productId}`);
  return data;
}

export async function createProduct(input: ProductCreateInput): Promise<ProductAdmin> {
  const { data } = await staffApi.post<ProductAdmin>("/products", input);
  return data;
}

export async function updateProduct(productId: string, input: ProductUpdateInput): Promise<ProductAdmin> {
  const { data } = await staffApi.patch<ProductAdmin>(`/products/admin/${productId}`, input);
  return data;
}

export async function addVariant(productId: string, input: VariantCreateInput): Promise<Variant> {
  const { data } = await staffApi.post<Variant>(`/products/admin/${productId}/variants`, input);
  return data;
}

export async function updateVariant(variantId: string, input: VariantUpdateInput): Promise<Variant> {
  const { data } = await staffApi.patch<Variant>(`/products/admin/variants/${variantId}`, input);
  return data;
}

export async function adjustStock(variantId: string, delta: number, reason: string): Promise<Variant> {
  const { data } = await staffApi.post<Variant>(`/products/admin/variants/${variantId}/adjust-stock`, { delta, reason });
  return data;
}

export async function getVariantByBarcode(barcode: string): Promise<Variant> {
  const { data } = await staffApi.get<Variant>(`/products/admin/variants/by-barcode/${barcode}`);
  return data;
}

// No admin image *delete* endpoint exists on the backend (only
// upload + is_primary at upload time) — a real, if minor, gap; noted
// here rather than routed around with a new endpoint, since a
// mis-uploaded image is rare and staff can still add a correct one.
export async function uploadProductImage(productId: string, file: File, isPrimary: boolean): Promise<ApiComponents["schemas"]["ImageOut"]> {
  const form = new FormData();
  form.set("file", file);
  const { data } = await staffApi.post(`/products/admin/${productId}/images`, form, {
    params: { is_primary: isPrimary },
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function importCatalogCsv(file: File): Promise<ImportSummary> {
  const form = new FormData();
  form.set("file", file);
  const { data } = await staffApi.post<ImportSummary>("/products/admin/import", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function exportCatalogCsvUrl(): Promise<string> {
  const { data } = await staffApi.get<Blob>("/products/admin/export.csv", { responseType: "blob" });
  return URL.createObjectURL(data);
}
