"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  exportCatalogCsvUrl,
  flattenCategoryTree,
  getCategoryTree,
  importCatalogCsv,
  listAdminProducts,
} from "@/lib/api/admin-catalog";
import type { CategoryTree, ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

export default function CatalogPage() {
  const [categories, setCategories] = useState<CategoryTree[]>([]);
  const [categoryId, setCategoryId] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("");
  const [q, setQ] = useState("");
  const [products, setProducts] = useState<ProductAdmin[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [importSummary, setImportSummary] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    getCategoryTree()
      .then(setCategories)
      .catch(() => {});
  }, []);

  useEffect(() => {
    listAdminProducts({
      categoryId: categoryId || undefined,
      isActive: activeFilter === "" ? undefined : activeFilter === "true",
      q: q || undefined,
    })
      .then(setProducts)
      .catch((err) => setError(errorMessage(err)));
  }, [categoryId, activeFilter, q]);

  async function reload() {
    const data = await listAdminProducts({
      categoryId: categoryId || undefined,
      isActive: activeFilter === "" ? undefined : activeFilter === "true",
      q: q || undefined,
    });
    setProducts(data);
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
      await reload();
    } catch (err) {
      setError(errorMessage(err, "Could not import this file."));
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  const flatCategories = flattenCategoryTree(categories);
  const categoryName = (id: string) => flatCategories.find((c) => c.node.id === id)?.node.name ?? id;

  return (
    // No page-level <h1> — the admin topbar already shows "Catalog" for
    // this route (lib/admin/nav.ts's getPageTitle). The action buttons
    // that used to share this row with it now sit alone, right-aligned.
    <div className="flex flex-col gap-4">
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
          className="flex-1 min-w-[160px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
      </div>

      {products === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {products?.length === 0 && <p className="text-sm text-ink-soft">No products match these filters.</p>}

      <ul className="flex flex-col gap-2">
        {products?.map((product) => {
          const totalStock = product.variants.reduce((sum, v) => sum + v.stock_qty, 0);
          const lowStock = product.variants.some((v) => v.stock_qty > 0 && v.stock_qty <= product.low_stock_threshold);
          return (
            <li key={product.id}>
              <Link
                href={`/admin/catalog/products/${product.id}`}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface p-4 text-sm hover:border-accent"
              >
                <div className="flex flex-col gap-0.5">
                  <span className="text-ink">{product.name}</span>
                  <span className="text-xs text-ink-soft">
                    {categoryName(product.category_id)} · {product.variants.length} variant{product.variants.length === 1 ? "" : "s"}
                  </span>
                </div>
                <span className="text-xs text-ink-soft">
                  Stock {totalStock}
                  {lowStock && <span className="ml-1 text-warn">(low)</span>}
                </span>
                <span
                  className={`rounded-full px-2.5 py-1 text-xs ${product.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
                >
                  {product.is_active ? "Active" : "Disabled"}
                </span>
                <span className="font-semibold text-ink">{formatInr(product.base_price)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
