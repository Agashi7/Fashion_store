"use client";

import { useEffect, useState } from "react";
import { createCoupon, listCoupons, updateCoupon } from "@/lib/api/admin-coupons";
import type { Coupon, CouponCreateInput, DiscountType } from "@/lib/api/admin-coupons";
import { flattenCategoryTree, getCategoryTree, listAdminProducts } from "@/lib/api/admin-catalog";
import type { Category, ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

const emptyForm = (): CouponCreateInput => ({
  code: "",
  discount_type: "flat",
  value: 0,
  min_order_value: null,
  expires_at: null,
  usage_limit: null,
  per_user_limit: 1,
  is_active: true,
  category_ids: [],
  product_ids: [],
});

// require_any_staff on the backend, unlike the rest of F10 — a discount
// code is catalog/marketing upkeep, not a financial control.
export default function CouponsPage() {
  const [coupons, setCoupons] = useState<Coupon[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [form, setForm] = useState<CouponCreateInput>(emptyForm());
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [categories, setCategories] = useState<{ node: Category; depth: number }[]>([]);
  const [products, setProducts] = useState<ProductAdmin[]>([]);

  async function load() {
    setCoupons(await listCoupons());
  }

  useEffect(() => {
    listCoupons()
      .then(setCoupons)
      .catch((err) => setError(errorMessage(err, "Could not load coupons — you may not have permission.")));
    getCategoryTree()
      .then((tree) => setCategories(flattenCategoryTree(tree)))
      .catch(() => {});
    listAdminProducts()
      .then(setProducts)
      .catch(() => {});
  }, []);

  async function handleCreate() {
    setIsSaving(true);
    setError(null);
    try {
      await createCoupon(form);
      setForm(emptyForm());
      setIsCreating(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not create this coupon — check the code isn't already taken."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleActive(coupon: Coupon) {
    setBusyId(coupon.id);
    try {
      await updateCoupon(coupon.id, { is_active: !coupon.is_active });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  function toggleCategory(id: string) {
    setForm((f) => ({
      ...f,
      category_ids: f.category_ids?.includes(id) ? f.category_ids.filter((c) => c !== id) : [...(f.category_ids ?? []), id],
    }));
  }
  function toggleProduct(id: string) {
    setForm((f) => ({
      ...f,
      product_ids: f.product_ids?.includes(id) ? f.product_ids.filter((p) => p !== id) : [...(f.product_ids ?? []), id],
    }));
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Coupons" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex max-w-2xl flex-col gap-4">

      {error && <p className="text-sm text-danger">{error}</p>}
      {coupons === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {coupons?.length === 0 && <p className="text-sm text-ink-soft">No coupons yet.</p>}

      <ul className="flex flex-col gap-3">
        {coupons?.map((coupon) => (
          <CouponRow key={coupon.id} coupon={coupon} busy={busyId === coupon.id} onToggleActive={() => handleToggleActive(coupon)} />
        ))}
      </ul>

      {isCreating ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <div className="flex gap-2">
            <input
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
              placeholder="Code (e.g. DIWALI200)"
              className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm font-mono"
            />
            <select
              value={form.discount_type}
              onChange={(e) => setForm({ ...form, discount_type: e.target.value as DiscountType })}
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
              onChange={(e) => setForm({ ...form, value: Number(e.target.value) })}
              className="rounded-md border border-line bg-bg px-3 py-2"
            />
          </label>
          <div className="flex gap-2">
            <label className="flex flex-1 flex-col gap-1.5 text-sm text-ink">
              Min order value (optional)
              <input
                type="number"
                min={0}
                value={form.min_order_value ?? ""}
                onChange={(e) => setForm({ ...form, min_order_value: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-3 py-2"
              />
            </label>
            <label className="flex flex-1 flex-col gap-1.5 text-sm text-ink">
              Expires (optional)
              <input
                type="date"
                value={form.expires_at ? form.expires_at.slice(0, 10) : ""}
                onChange={(e) => setForm({ ...form, expires_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
                className="rounded-md border border-line bg-bg px-3 py-2"
              />
            </label>
          </div>
          <div className="flex gap-2">
            <label className="flex flex-1 flex-col gap-1.5 text-sm text-ink">
              Total usage limit (optional)
              <input
                type="number"
                min={1}
                value={form.usage_limit ?? ""}
                onChange={(e) => setForm({ ...form, usage_limit: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-3 py-2"
              />
            </label>
            <label className="flex flex-1 flex-col gap-1.5 text-sm text-ink">
              Per-customer limit
              <input
                type="number"
                min={1}
                value={form.per_user_limit}
                onChange={(e) => setForm({ ...form, per_user_limit: Number(e.target.value) })}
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
            <button type="button" onClick={handleCreate} disabled={isSaving || !form.code || !form.value} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Creating…" : "Create coupon"}
            </button>
            <button type="button" onClick={() => setIsCreating(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsCreating(true)} className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent">
          + New coupon
        </button>
      )}
    </div>
  );

  function CouponRow({
    coupon,
    busy,
    onToggleActive,
  }: {
    coupon: Coupon;
    busy: boolean;
    onToggleActive: () => void;
  }) {
    const discount = coupon.discount_type === "percent" ? `${coupon.value}%` : INR.format(coupon.value);
    return (
      <li className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-mono text-ink">{coupon.code}</span>
          <button
            type="button"
            onClick={onToggleActive}
            disabled={busy}
            className={`rounded-full px-2.5 py-1 text-xs ${coupon.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
          >
            {coupon.is_active ? "Active" : "Disabled"}
          </button>
        </div>
        <div className="flex flex-wrap gap-3 text-xs text-ink-soft">
          <span>{discount} off</span>
          {coupon.min_order_value != null && <span>min order {INR.format(coupon.min_order_value)}</span>}
          {coupon.expires_at && <span>expires {new Date(coupon.expires_at).toLocaleDateString("en-IN")}</span>}
          <span>
            used {coupon.used_count}
            {coupon.usage_limit != null ? ` / ${coupon.usage_limit}` : ""}
          </span>
          <span>{coupon.per_user_limit}/customer</span>
        </div>
      </li>
    );
  }
}
