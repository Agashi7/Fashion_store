"use client";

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

  return (
    <div className="flex max-w-lg flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">New product</h1>

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Name
          <input value={name} onChange={(e) => handleNameChange(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Slug
          <input
            value={slug}
            onChange={(e) => {
              setSlug(e.target.value);
              setSlugTouched(true);
            }}
            className="rounded-md border border-line bg-bg px-3 py-2 font-mono text-xs"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Category
          <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2">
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
          <input type="number" value={basePrice} onChange={(e) => setBasePrice(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Fabric (optional)
          <input value={fabric} onChange={(e) => setFabric(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Low stock threshold
          <input type="number" value={lowStockThreshold} onChange={(e) => setLowStockThreshold(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
      </div>

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <h2 className="text-sm font-medium text-ink">First variant (optional — more can be added afterward)</h2>
        <div className="flex gap-2">
          <input value={variantSize} onChange={(e) => setVariantSize(e.target.value)} placeholder="Size" className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          <input value={variantColor} onChange={(e) => setVariantColor(e.target.value)} placeholder="Colour" className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm" />
        </div>
        <input value={variantSku} onChange={(e) => setVariantSku(e.target.value)} placeholder="SKU" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
        <input type="number" value={variantStock} onChange={(e) => setVariantStock(e.target.value)} placeholder="Stock quantity" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
      </div>

      <button
        type="button"
        onClick={handleSubmit}
        disabled={isSaving || !name || !slug || !categoryId || !basePrice}
        className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
      >
        {isSaving ? "Creating…" : "Create product"}
      </button>
      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}
