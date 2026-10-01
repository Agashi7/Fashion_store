"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { createProduct, flattenCategoryTree, getCategoryTree } from "@/lib/api/admin-catalog";
import type { CategoryTree, ProductCreateInput } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

function slugify(text: string): string {
  return text
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/(^-|-$)/g, "");
}

export default function NewProductPage() {
  const router = useRouter();
  const [categories, setCategories] = useState<CategoryTree[]>([]);
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugTouched, setSlugTouched] = useState(false);
  const [categoryId, setCategoryId] = useState("");
  const [basePrice, setBasePrice] = useState("");
  const [fabric, setFabric] = useState("");
  const [lowStockThreshold, setLowStockThreshold] = useState("5");

  const [variantSize, setVariantSize] = useState("Free Size");
  const [variantColor, setVariantColor] = useState("");
  const [variantSku, setVariantSku] = useState("");
  const [variantStock, setVariantStock] = useState("0");

  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getCategoryTree()
      .then(setCategories)
      .catch(() => {});
  }, []);

  function handleNameChange(value: string) {
    setName(value);
    if (!slugTouched) setSlug(slugify(value));
  }

  async function handleSubmit() {
    setIsSaving(true);
    setError(null);
    try {
      const payload: ProductCreateInput = {
        name,
        slug,
        category_id: categoryId,
        base_price: Number(basePrice),
        fabric: fabric || null,
        low_stock_threshold: Number(lowStockThreshold) || 5,
        is_active: true,
        variants: variantSku
          ? [
              {
                size: variantSize, color: variantColor, sku: variantSku, price: Number(basePrice),
                stock_qty: Number(variantStock) || 0, out_of_stock_behavior: "auto_hide", is_active: true,
              },
            ]
          : [],
      };
      const product = await createProduct(payload);
      router.push(`/admin/catalog/products/${product.id}`);
    } catch (err) {
      setError(errorMessage(err, "Could not create this product — check the slug and SKU are unique."));
    } finally {
      setIsSaving(false);
    }
  }

  const flatCategories = flattenCategoryTree(categories);

  const input = "rounded-md border border-line bg-bg px-3 py-2 text-sm";

  return (
    <div className="flex max-w-5xl flex-col gap-4">
      <div className="flex flex-col gap-0.5">
        <h2 className="text-lg font-semibold text-ink">New product</h2>
        <p className="text-sm text-ink-soft">Add the basics now — photos, more variants and translations come after it is created.</p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] lg:items-start">
        <div className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-4">
          <h3 className="text-sm font-medium text-ink">Details</h3>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label className="flex flex-col gap-1.5 text-sm text-ink sm:col-span-2">
              Name
              <input value={name} onChange={(e) => handleNameChange(e.target.value)} className={input} />
            </label>
            <label className="flex flex-col gap-1.5 text-sm text-ink sm:col-span-2">
              Slug
              <input
                value={slug}
                onChange={(e) => {
                  setSlug(e.target.value);
                  setSlugTouched(true);
                }}
                className={`${input} font-mono text-xs`}
              />
              <span className="text-xs text-ink-soft">The product’s web address. Filled in from the name; edit it if you like.</span>
            </label>
            <label className="flex flex-col gap-1.5 text-sm text-ink">
              Category
              <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className={input}>
                <option value="">Select a category…</option>
                {flatCategories.map(({ node, depth }) => (
                  <option key={node.id} value={node.id}>
                    {"—".repeat(depth)} {node.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1.5 text-sm text-ink">
              Base price (₹)
              <input type="number" min="0" value={basePrice} onChange={(e) => setBasePrice(e.target.value)} className={input} />
            </label>
            <label className="flex flex-col gap-1.5 text-sm text-ink">
              Fabric (optional)
              <input value={fabric} onChange={(e) => setFabric(e.target.value)} className={input} />
            </label>
            <label className="flex flex-col gap-1.5 text-sm text-ink">
              Low stock threshold
              <input type="number" min="0" value={lowStockThreshold} onChange={(e) => setLowStockThreshold(e.target.value)} className={input} />
            </label>
          </div>
        </div>

        <div className="flex flex-col gap-4">
          <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
            <div>
              <h3 className="text-sm font-medium text-ink">First variant</h3>
              <p className="text-xs text-ink-soft">Optional — more can be added afterward.</p>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <input value={variantSize} onChange={(e) => setVariantSize(e.target.value)} placeholder="Size" aria-label="Size" className={input} />
              <input value={variantColor} onChange={(e) => setVariantColor(e.target.value)} placeholder="Colour" aria-label="Colour" className={input} />
            </div>
            <input value={variantSku} onChange={(e) => setVariantSku(e.target.value)} placeholder="SKU" aria-label="SKU" className={input} />
            <input type="number" min="0" value={variantStock} onChange={(e) => setVariantStock(e.target.value)} placeholder="Stock quantity" aria-label="Stock quantity" className={input} />
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={handleSubmit}
              disabled={isSaving || !name || !slug || !categoryId || !basePrice}
              className="rounded-md bg-accent px-5 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
            >
              {isSaving ? "Creating…" : "Create product"}
            </button>
            <Link href="/admin/catalog" className="text-sm text-ink-soft underline-offset-4 hover:text-ink hover:underline">
              Cancel
            </Link>
          </div>
          {error && <p role="alert" className="text-sm text-danger">{error}</p>}
        </div>
      </div>
    </div>
  );
}
