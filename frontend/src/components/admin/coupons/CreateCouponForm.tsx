"use client";

import type { Category, ProductAdmin } from "@/lib/api/admin-catalog";
import type { CouponCreateInput, DiscountType } from "@/lib/api/admin-coupons";

/** The "+ Create New Coupon" form. State lives in the page; this renders it. */
export function CreateCouponForm({
  form,
  onChange,
  categories,
  products,
  isSaving,
  onSubmit,
}: {
  form: CouponCreateInput;
  onChange: (next: CouponCreateInput) => void;
  categories: { node: Category; depth: number }[];
  products: ProductAdmin[];
  isSaving: boolean;
  onSubmit: () => void;
}) {
  function toggleCategory(id: string) {
    onChange({
      ...form,
      category_ids: form.category_ids?.includes(id) ? form.category_ids.filter((c) => c !== id) : [...(form.category_ids ?? []), id],
    });
  }
  function toggleProduct(id: string) {
    onChange({
      ...form,
      product_ids: form.product_ids?.includes(id) ? form.product_ids.filter((p) => p !== id) : [...(form.product_ids ?? []), id],
    });
  }

  return (
  <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
    <div className="flex flex-wrap gap-2">
      <input
        value={form.code}
        onChange={(e) => onChange({ ...form, code: e.target.value.toUpperCase() })}
        placeholder="Code (e.g. DIWALI200)"
        className="min-w-[160px] flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm font-mono"
      />
      <select
        value={form.discount_type}
        onChange={(e) => onChange({ ...form, discount_type: e.target.value as DiscountType })}
        className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
      >
        <option value="flat">Flat ₹</option>
        <option value="percent">Percent %</option>
      </select>
    </div>
    <label className="flex flex-col gap-1.5 text-sm text-ink">
      {form.discount_type === "percent" ? "Discount (%)" : "Discount amount (₹)"}
      <input
        type="number"
        min={0}
        value={form.value || ""}
        onChange={(e) => onChange({ ...form, value: Number(e.target.value) })}
        className="rounded-md border border-line bg-bg px-3 py-2"
      />
    </label>
    <div className="flex flex-wrap gap-2">
      <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
        Min order value (optional)
        <input
          type="number"
          min={0}
          value={form.min_order_value ?? ""}
          onChange={(e) => onChange({ ...form, min_order_value: e.target.value ? Number(e.target.value) : null })}
          className="rounded-md border border-line bg-bg px-3 py-2"
        />
      </label>
      <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
        Expires (optional)
        <input
          type="date"
          value={form.expires_at ? form.expires_at.slice(0, 10) : ""}
          onChange={(e) => onChange({ ...form, expires_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
          className="rounded-md border border-line bg-bg px-3 py-2"
        />
      </label>
    </div>
    <div className="flex flex-wrap gap-2">
      <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
        Total usage limit (optional)
        <input
          type="number"
          min={1}
          value={form.usage_limit ?? ""}
          onChange={(e) => onChange({ ...form, usage_limit: e.target.value ? Number(e.target.value) : null })}
          className="rounded-md border border-line bg-bg px-3 py-2"
        />
      </label>
      <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
        Per-customer limit
        <input
          type="number"
          min={1}
          value={form.per_user_limit}
          onChange={(e) => onChange({ ...form, per_user_limit: Number(e.target.value) })}
          className="rounded-md border border-line bg-bg px-3 py-2"
        />
      </label>
    </div>

    <details className="rounded-md border border-line p-3 text-sm">
      <summary className="cursor-pointer text-ink-soft">Restrict to categories/products (optional — leave empty for storewide)</summary>
      <div className="mt-3 flex flex-col gap-3">
        <div>
          <p className="mb-1 text-xs text-ink-soft">Categories</p>
          <div className="flex max-h-32 flex-col gap-1 overflow-y-auto">
            {categories.map(({ node, depth }) => (
              <label key={node.id} className="flex items-center gap-2 text-xs text-ink" style={{ paddingLeft: depth * 12 }}>
                <input type="checkbox" checked={form.category_ids?.includes(node.id) ?? false} onChange={() => toggleCategory(node.id)} />
                {node.name}
              </label>
            ))}
          </div>
        </div>
        <div>
          <p className="mb-1 text-xs text-ink-soft">Products</p>
          <div className="flex max-h-32 flex-col gap-1 overflow-y-auto">
            {products.map((p) => (
              <label key={p.id} className="flex items-center gap-2 text-xs text-ink">
                <input type="checkbox" checked={form.product_ids?.includes(p.id) ?? false} onChange={() => toggleProduct(p.id)} />
                {p.name}
              </label>
            ))}
          </div>
        </div>
      </div>
    </details>

    <div className="flex gap-2">
      <button
        type="button"
        onClick={onSubmit}
        disabled={isSaving || !form.code || !form.value}
        className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
      >
        {isSaving ? "Creating…" : "Create coupon"}
      </button>
    </div>
  </div>
  );
}
