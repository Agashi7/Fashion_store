"use client";

import { use, useEffect, useState } from "react";
import {
  addVariant,
  adjustStock,
  flattenCategoryTree,
  getAdminProduct,
  getCategoryTree,
  updateProduct,
  updateVariant,
  deleteProductImage,
  uploadProductImage,
} from "@/lib/api/admin-catalog";
import type { CategoryTree, ProductAdmin, ProductUpdateInput, Variant, VariantCreateInput } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

export default function ProductDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [product, setProduct] = useState<ProductAdmin | null>(null);
  const [categories, setCategories] = useState<CategoryTree[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function reload() {
    const data = await getAdminProduct(id);
    setProduct(data);
    return data;
  }

  useEffect(() => {
    getAdminProduct(id)
      .then(setProduct)
      .catch((err) => setError(errorMessage(err, "Could not load this product.")));
    getCategoryTree()
      .then(setCategories)
      .catch(() => {});
  }, [id]);

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!product) return <p className="text-sm text-ink-soft">Loading…</p>;

  return (
    <div className="flex max-w-6xl flex-col gap-5">
      <h2 className="text-lg font-semibold text-ink">{product.name}</h2>
      {/* Wide screens: the photos sit beside the editable fields instead of
          leaving the right half of the page empty. */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,1fr)_22rem] xl:items-start">
        <div className="flex flex-col gap-5">
          <ProductForm product={product} categories={categories} onSaved={reload} />
          <VariantsSection product={product} onSaved={reload} />
        </div>
        <ImagesSection product={product} onSaved={reload} />
      </div>
    </div>
  );
}

function ProductForm({ product, categories, onSaved }: { product: ProductAdmin; categories: CategoryTree[]; onSaved: () => Promise<ProductAdmin> }) {
  const [form, setForm] = useState<ProductUpdateInput>({
    name: product.name,
    slug: product.slug,
    category_id: product.category_id,
    base_price: product.base_price,
    fabric: product.fabric,
    low_stock_threshold: product.low_stock_threshold,
    is_active: product.is_active,
  });
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Render-time reseed if a *different* product loads into this page
  // (e.g. after a client-side nav between two product ids) — same
  // pattern as PurchasePanel's variant reset.
  const [seededFor, setSeededFor] = useState(product.id);
  if (seededFor !== product.id) {
    setSeededFor(product.id);
    setForm({
      name: product.name, slug: product.slug, category_id: product.category_id, base_price: product.base_price,
      fabric: product.fabric, low_stock_threshold: product.low_stock_threshold, is_active: product.is_active,
    });
  }

  async function handleSave() {
    setIsSaving(true);
    setError(null);
    setSaved(false);
    try {
      await updateProduct(product.id, form);
      await onSaved();
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err, "Could not save these changes."));
    } finally {
      setIsSaving(false);
    }
  }

  const flatCategories = flattenCategoryTree(categories);

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-medium text-ink">Details</h2>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Name
          <input value={form.name ?? ""} onChange={(e) => setForm({ ...form, name: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Slug
          <input value={form.slug ?? ""} onChange={(e) => setForm({ ...form, slug: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2 font-mono text-xs" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Category
          <select value={form.category_id ?? ""} onChange={(e) => setForm({ ...form, category_id: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2">
            {flatCategories.map(({ node, depth }) => (
              <option key={node.id} value={node.id}>
                {"—".repeat(depth)} {node.name}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Base price (₹)
          <input type="number" value={form.base_price ?? 0} onChange={(e) => setForm({ ...form, base_price: Number(e.target.value) })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Fabric
          <input value={form.fabric ?? ""} onChange={(e) => setForm({ ...form, fabric: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Low stock threshold
          <input type="number" value={form.low_stock_threshold ?? 5} onChange={(e) => setForm({ ...form, low_stock_threshold: Number(e.target.value) })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
      </div>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={form.is_active ?? true} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
        Active (visible in the storefront)
      </label>
      <div className="flex items-center gap-3">
        <button type="button" onClick={handleSave} disabled={isSaving} className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
          {isSaving ? "Saving…" : "Save changes"}
        </button>
        {saved && !error && <span className="text-sm text-good">Saved.</span>}
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}

function VariantsSection({ product, onSaved }: { product: ProductAdmin; onSaved: () => Promise<ProductAdmin> }) {
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [newVariant, setNewVariant] = useState<VariantCreateInput>({
    size: "", color: "", sku: "", price: product.base_price, stock_qty: 0, out_of_stock_behavior: "auto_hide", is_active: true,
  });
  const [isSaving, setIsSaving] = useState(false);

  async function handleAddVariant() {
    setIsSaving(true);
    setError(null);
    try {
      await addVariant(product.id, newVariant);
      setIsAdding(false);
      setNewVariant({ size: "", color: "", sku: "", price: product.base_price, stock_qty: 0, out_of_stock_behavior: "auto_hide", is_active: true });
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not add this variant — check the SKU is unique."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-medium text-ink">Variants</h2>
      <ul className="flex flex-col gap-2">
        {product.variants.map((variant) => (
          <VariantRow key={variant.id} variant={variant} onSaved={onSaved} />
        ))}
      </ul>

      {isAdding ? (
        <div className="flex flex-col gap-2 border-t border-line pt-3">
          <div className="flex gap-2">
            <input value={newVariant.size} onChange={(e) => setNewVariant({ ...newVariant, size: e.target.value })} placeholder="Size" className="flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
            <input value={newVariant.color} onChange={(e) => setNewVariant({ ...newVariant, color: e.target.value })} placeholder="Colour" className="flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
          </div>
          <input value={newVariant.sku} onChange={(e) => setNewVariant({ ...newVariant, sku: e.target.value })} placeholder="SKU" className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
          <div className="flex gap-2">
            <input type="number" value={newVariant.price} onChange={(e) => setNewVariant({ ...newVariant, price: Number(e.target.value) })} placeholder="Price" className="flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
            <input type="number" value={newVariant.stock_qty} onChange={(e) => setNewVariant({ ...newVariant, stock_qty: Number(e.target.value) })} placeholder="Stock" className="flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={handleAddVariant} disabled={isSaving || !newVariant.size || !newVariant.color || !newVariant.sku} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Adding…" : "Add variant"}
            </button>
            <button type="button" onClick={() => setIsAdding(false)} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsAdding(true)} className="self-start rounded-md border border-accent px-3 py-1.5 text-xs font-medium text-accent">
          + Add variant
        </button>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}

function VariantRow({ variant, onSaved }: { variant: Variant; onSaved: () => Promise<ProductAdmin> }) {
  const [isEditingPrice, setIsEditingPrice] = useState(false);
  const [price, setPrice] = useState(String(variant.price));
  const [isAdjusting, setIsAdjusting] = useState(false);
  const [delta, setDelta] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSavePrice() {
    setBusy(true);
    setError(null);
    try {
      await updateVariant(variant.id, { price: Number(price) });
      await onSaved();
      setIsEditingPrice(false);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleActive() {
    setBusy(true);
    try {
      await updateVariant(variant.id, { is_active: !variant.is_active });
      await onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleAdjustStock() {
    if (!delta || !reason) return;
    setBusy(true);
    setError(null);
    try {
      await adjustStock(variant.id, Number(delta), reason);
      await onSaved();
      setIsAdjusting(false);
      setDelta("");
      setReason("");
    } catch (err) {
      setError(errorMessage(err, "Could not adjust stock."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="flex flex-col gap-2 rounded-md border border-line p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-ink">
            {variant.size} / {variant.color}
          </span>
          <span className="text-xs text-ink-soft font-mono">{variant.sku}</span>
        </div>
        <div className="flex items-center gap-2">
          {isEditingPrice ? (
            <>
              <input type="number" value={price} onChange={(e) => setPrice(e.target.value)} className="w-24 rounded-md border border-line bg-bg px-2 py-1 text-sm" />
              <button type="button" onClick={handleSavePrice} disabled={busy} className="text-xs text-accent underline">
                Save
              </button>
            </>
          ) : (
            <button type="button" onClick={() => setIsEditingPrice(true)} className="font-semibold text-ink underline decoration-dotted">
              {formatInr(variant.price)}
            </button>
          )}
          <span className="text-xs text-ink-soft">Stock: {variant.stock_qty}</span>
          <button
            type="button"
            onClick={handleToggleActive}
            disabled={busy}
            className={`rounded-full px-2 py-0.5 text-xs ${variant.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
          >
            {variant.is_active ? "Active" : "Disabled"}
          </button>
          <button type="button" onClick={() => setIsAdjusting((v) => !v)} className="text-xs text-accent underline">
            Adjust stock
          </button>
        </div>
      </div>
      {isAdjusting && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-2">
          <input
            type="number"
            value={delta}
            onChange={(e) => setDelta(e.target.value)}
            placeholder="± quantity"
            className="w-28 rounded-md border border-line bg-bg px-2 py-1 text-xs"
          />
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Reason (e.g. sold in-store)"
            className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1 text-xs"
          />
          <button type="button" onClick={handleAdjustStock} disabled={busy || !delta || !reason} className="rounded-md bg-accent px-3 py-1 text-xs font-semibold text-accent-ink disabled:opacity-50">
            Apply
          </button>
        </div>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}

function ImagesSection({ product, onSaved }: { product: ProductAdmin; onSaved: () => Promise<ProductAdmin> }) {
  const [isPrimary, setIsPrimary] = useState(product.images.length === 0);
  const [isUploading, setIsUploading] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleUpload(file: File) {
    setIsUploading(true);
    setError(null);
    try {
      await uploadProductImage(product.id, file, isPrimary);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not upload this image."));
    } finally {
      setIsUploading(false);
    }
  }

  async function handleDelete(imageId: string) {
    if (!window.confirm("Remove this image from the product?")) return;
    setDeletingId(imageId);
    setError(null);
    try {
      await deleteProductImage(product.id, imageId);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not remove this image."));
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-medium text-ink">Images</h2>
      {product.images.length === 0 ? (
        <p className="text-sm text-ink-soft">No photos yet.</p>
      ) : (
        <div className="flex flex-wrap gap-3">
          {product.images.map((img) => (
            // admin tool showing a Cloudinary-hosted thumbnail; not worth
            // the fixed-dimension ceremony next/image wants for a small
            // uncropped preview grid.
            <div key={img.id} className="group relative h-28 w-28 overflow-hidden rounded-lg border border-line bg-bg">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={img.url} alt="" className="h-full w-full object-cover" />
              {img.is_primary && (
                <span className="absolute bottom-1.5 left-1.5 rounded-full bg-accent px-2 py-0.5 text-[10px] font-semibold text-accent-ink shadow-sm">
                  Primary
                </span>
              )}
              <button
                type="button"
                onClick={() => handleDelete(img.id)}
                disabled={deletingId !== null}
                aria-label="Remove image"
                title="Remove image"
                className="absolute right-1.5 top-1.5 flex h-6 w-6 items-center justify-center rounded-full bg-surface/95 text-danger shadow-sm hover:bg-danger hover:text-white disabled:opacity-50"
              >
                {deletingId === img.id ? (
                  <span aria-hidden="true">…</span>
                ) : (
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
                    <line x1="6" y1="6" x2="18" y2="18" /><line x1="18" y1="6" x2="6" y2="18" />
                  </svg>
                )}
              </button>
            </div>
          ))}
        </div>
      )}
      <label className="flex items-center gap-2 text-sm text-ink">
        <input type="checkbox" checked={isPrimary} onChange={(e) => setIsPrimary(e.target.checked)} />
        Set as primary image
      </label>
      <label className="flex cursor-pointer flex-col items-center gap-1 rounded-lg border border-dashed border-line px-4 py-5 text-center text-sm text-ink-soft focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/30 hover:border-accent">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" y1="3" x2="12" y2="15" />
        </svg>
        <span className="font-medium text-ink">{isUploading ? "Uploading…" : "Upload a photo"}</span>
        <span className="text-xs">JPG, PNG or WebP</span>
        <input
          type="file"
          accept="image/*"
          aria-label="Upload product image"
          onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])}
          disabled={isUploading}
          className="sr-only"
        />
      </label>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}
