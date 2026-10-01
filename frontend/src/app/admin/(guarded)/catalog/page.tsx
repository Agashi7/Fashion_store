"use client";

import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useUrlSearch } from "@/lib/admin/use-url-search";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { Thumb } from "@/components/admin/Thumb";
import {
  exportCatalogCsvUrl,
  flattenCategoryTree,
  getCategoryTree,
  importCatalogCsv,
  listAdminProductsPage,
} from "@/lib/api/admin-catalog";
import type { CategoryTree, ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

const PAGE_SIZE = 20;

// useSearchParams() (the topbar's ?q=) needs a Suspense boundary.
export default function CatalogPage() {
  return (
    <Suspense fallback={null}>
      <Catalog />
    </Suspense>
  );
}

function Catalog() {
  const router = useRouter();
  const [categories, setCategories] = useState<CategoryTree[]>([]);
  const [categoryId, setCategoryId] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("");
  const [q, setQ] = useUrlSearch();
  const [page, setPage] = useState(0);

  const [products, setProducts] = useState<ProductAdmin[] | null>(null);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [importSummary, setImportSummary] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // A separate, always-unfiltered fetch for the KPI row — so "Total
  // products"/"Active"/"Disabled" reflect the whole catalog regardless
  // of whatever category/status/search filter is narrowing the table
  // below, same "overview stays independent of the filter" idea used on
  // the Orders and Customers pages. Each is a real count from the
  // backend's own total (limit=1 just to keep the response tiny — the
  // count itself is unaffected by limit).
  const [kpis, setKpis] = useState<{ total: number; active: number; disabled: number } | null>(null);

  useEffect(() => {
    getCategoryTree()
      .then(setCategories)
      .catch(() => {});
  }, []);

  useEffect(() => {
    Promise.all([
      listAdminProductsPage({ limit: 1 }),
      listAdminProductsPage({ limit: 1, isActive: true }),
      listAdminProductsPage({ limit: 1, isActive: false }),
    ])
      .then(([all, active, disabled]) => setKpis({ total: all.total, active: active.total, disabled: disabled.total }))
      .catch(() => setKpis(null));
  }, []);

  useEffect(() => {
    listAdminProductsPage({
      categoryId: categoryId || undefined,
      isActive: activeFilter === "" ? undefined : activeFilter === "true",
      q: q || undefined,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    })
      .then((data) => {
        setProducts(data.items);
        setTotal(data.total);
      })
      .catch((err) => setError(errorMessage(err)));
  }, [categoryId, activeFilter, q, page]);

  // Re-fetches the current page after an import changes the catalog —
  // an explicit call from an event handler, not an effect, so setting
  // state here directly is fine.
  async function fetchProducts() {
    const data = await listAdminProductsPage({
      categoryId: categoryId || undefined,
      isActive: activeFilter === "" ? undefined : activeFilter === "true",
      q: q || undefined,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
    });
    setProducts(data.items);
    setTotal(data.total);
  }

  // A new filter invalidates the current page — adjusted here, at render
  // time (same pattern as the Customers page's own search-reset), rather
  // than in its own effect.
  const filterSignature = `${categoryId}|${activeFilter}|${q}`;
  const [pagedForSignature, setPagedForSignature] = useState(filterSignature);
  if (pagedForSignature !== filterSignature) {
    setPagedForSignature(filterSignature);
    setPage(0);
  }

  async function handleExport() {
    try {
      const url = await exportCatalogCsvUrl();
      window.open(url, "_blank");
    } catch (err) {
      setError(errorMessage(err, "Could not export the catalog."));
    }
  }

  async function handleImport(file: File) {
    setError(null);
    setImportSummary(null);
    try {
      const summary = await importCatalogCsv(file);
      setImportSummary(
        `Created ${summary.products_created} product(s), updated ${summary.products_updated}; ` +
          `${summary.variants_created} variant(s) created, ${summary.variants_updated} updated.` +
          (summary.errors.length ? ` ${summary.errors.length} row(s) had errors.` : ""),
      );
      await fetchProducts();
    } catch (err) {
      setError(errorMessage(err, "Could not import this file."));
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  const flatCategories = flattenCategoryTree(categories);
  const categoryName = (id: string) => flatCategories.find((c) => c.node.id === id)?.node.name ?? id;

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    // No page-level <h1> — the admin topbar already shows "Catalog" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        <StatCard label="Total products" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Active" value={kpis ? String(kpis.active) : "…"} />
        <StatCard label="Disabled" value={kpis ? String(kpis.disabled) : "…"} />
      </div>

      <div className="flex flex-wrap justify-end gap-2">
        <Link href="/admin/catalog/categories" className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent">
          Categories
        </Link>
        <button type="button" onClick={handleExport} className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent">
          Export CSV
        </button>
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent"
        >
          Import CSV
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".csv"
          hidden
          onChange={(e) => e.target.files?.[0] && handleImport(e.target.files[0])}
        />
        <Link href="/admin/catalog/products/new" className="rounded-md bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink">
          + New product
        </Link>
      </div>

      {importSummary && <p className="text-sm text-good">{importSummary}</p>}
      {error && <p className="text-sm text-danger">{error}</p>}

      <div className="flex flex-wrap gap-3 rounded-lg border border-line bg-surface p-3">
        <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm">
          <option value="">All categories</option>
          {flatCategories.map(({ node, depth }) => (
            <option key={node.id} value={node.id}>
              {"—".repeat(depth)} {node.name}
            </option>
          ))}
        </select>
        <select
          value={activeFilter}
          onChange={(e) => setActiveFilter(e.target.value as "" | "true" | "false")}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        >
          <option value="">Active + inactive</option>
          <option value="true">Active only</option>
          <option value="false">Inactive only</option>
        </select>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search by name…"
          className="min-w-[160px] flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
      </div>

      {products === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {products?.length === 0 && <p className="text-sm text-ink-soft">No products match these filters.</p>}

      {products && products.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per product reads better
              there. sm and up: the table. Same real data either way. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {products.map((product) => {
              const { totalStock, lowStock } = stockSummary(product);
              return (
                <li key={product.id}>
                  <Link
                    href={`/admin/catalog/products/${product.id}`}
                    className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm hover:border-accent"
                  >
                    <div className="flex items-center gap-3">
                      <Thumb url={product.images[0]?.url} alt={product.name} />
                      <div className="flex min-w-0 flex-1 flex-col">
                        <span className="truncate text-ink">{product.name}</span>
                        <span className="text-xs text-ink-soft">
                          {categoryName(product.category_id)} · {product.variants.length} variant{product.variants.length === 1 ? "" : "s"}
                        </span>
                      </div>
                      <span className="font-semibold text-ink">{formatInr(product.base_price)}</span>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs text-ink-soft">
                        Stock {totalStock}
                        {lowStock && <span className="ml-1 text-warn">(low)</span>}
                      </span>
                      <span className={`rounded-full px-2.5 py-1 text-xs ${product.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}>
                        {product.is_active ? "Active" : "Disabled"}
                      </span>
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[760px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Product</th>
                  <th className="px-4 py-3 font-medium">Category</th>
                  <th className="px-4 py-3 font-medium">Variants</th>
                  <th className="px-4 py-3 font-medium">Stock</th>
                  <th className="px-4 py-3 font-medium">Price</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {products.map((product) => {
                  const { totalStock, lowStock } = stockSummary(product);
                  return (
                    <tr
                      key={product.id}
                      onClick={() => router.push(`/admin/catalog/products/${product.id}`)}
                      className="cursor-pointer border-b border-line last:border-0 hover:bg-bg"
                    >
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-3">
                          <Thumb url={product.images[0]?.url} alt={product.name} />
                          <span className="text-ink">{product.name}</span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-ink-soft">{categoryName(product.category_id)}</td>
                      <td className="px-4 py-3 text-ink-soft">{product.variants.length}</td>
                      <td className="px-4 py-3 text-ink-soft">
                        {totalStock}
                        {lowStock && <span className="ml-1 text-warn">(low)</span>}
                      </td>
                      <td className="px-4 py-3 font-semibold text-ink">{formatInr(product.base_price)}</td>
                      <td className="px-4 py-3">
                        <span className={`rounded-full px-2.5 py-1 text-xs ${product.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}>
                          {product.is_active ? "Active" : "Disabled"}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={total} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function stockSummary(product: ProductAdmin): { totalStock: number; lowStock: boolean } {
  const totalStock = product.variants.reduce((sum, v) => sum + v.stock_qty, 0);
  const lowStock = product.variants.some((v) => v.stock_qty > 0 && v.stock_qty <= product.low_stock_threshold);
  return { totalStock, lowStock };
}
