"use client";

import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { createCoupon, listCoupons, updateCoupon } from "@/lib/api/admin-coupons";
import type { Coupon, CouponCreateInput, DiscountType } from "@/lib/api/admin-coupons";
import { flattenCategoryTree, getCategoryTree, listAdminProducts } from "@/lib/api/admin-catalog";
import type { Category, ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

// Derived, not stored — a coupon carries only `is_active`/`expires_at`,
// same fields the checkout-time validator (coupons/service.py) itself
// checks. "Disabled" wins over "Expired" when both are true (an admin
// who disabled a coupon meant to disable it, whether or not it also
// happens to be past its date).
type DerivedStatus = "active" | "expired" | "disabled";
function deriveStatus(coupon: Coupon, now: number): DerivedStatus {
  if (!coupon.is_active) return "disabled";
  if (coupon.expires_at && new Date(coupon.expires_at).getTime() < now) return "expired";
  return "active";
}
const STATUS_LABEL: Record<DerivedStatus, string> = { active: "Active", expired: "Expired", disabled: "Disabled" };
const STATUS_STYLE: Record<DerivedStatus, string> = {
  active: "bg-good-soft text-good",
  expired: "bg-warn-soft text-warn",
  disabled: "bg-danger/10 text-danger",
};
const STATUS_TABS: (DerivedStatus | "all")[] = ["all", "active", "expired", "disabled"];
const PAGE_SIZE = 10;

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

function discountLabel(coupon: Coupon): string {
  return coupon.discount_type === "percent" ? `${coupon.value}%` : INR.format(coupon.value);
}

// require_any_staff on the backend, unlike the rest of F10 — a discount
// code is catalog/marketing upkeep, not a financial control.
export default function CouponsPage() {
  const [statusTab, setStatusTab] = useState<DerivedStatus | "all">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);

  const [coupons, setCoupons] = useState<Coupon[] | null>(null);
  // The cutoff "expired" is measured against — captured once per real
  // fetch rather than called as Date.now() inside a render-time useMemo
  // (react-hooks/purity rejects an impure call there).
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [form, setForm] = useState<CouponCreateInput>(emptyForm());
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [categories, setCategories] = useState<{ node: Category; depth: number }[]>([]);
  const [products, setProducts] = useState<ProductAdmin[]>([]);

  async function load() {
    const rows = await listCoupons();
    setCoupons(rows);
    setFetchedAt(Date.now());
  }

  useEffect(() => {
    listCoupons()
      .then((rows) => {
        setCoupons(rows);
        setFetchedAt(Date.now());
      })
      .catch((err) => setError(errorMessage(err, "Could not load coupons — you may not have permission.")));
    getCategoryTree()
      .then((tree) => setCategories(flattenCategoryTree(tree)))
      .catch(() => {});
    listAdminProducts()
      .then(setProducts)
      .catch(() => {});
  }, []);

  const kpis = useMemo(() => {
    if (!coupons || fetchedAt == null) return null;
    const statuses = coupons.map((c) => deriveStatus(c, fetchedAt));
    return {
      total: coupons.length,
      active: statuses.filter((s) => s === "active").length,
      expired: statuses.filter((s) => s === "expired").length,
      redemptions: coupons.reduce((sum, c) => sum + c.used_count, 0),
    };
  }, [coupons, fetchedAt]);

  const rows = useMemo(() => {
    if (!coupons || fetchedAt == null) return null;
    let filtered =
      statusTab === "all" ? coupons : coupons.filter((c) => deriveStatus(c, fetchedAt) === statusTab);
    const q = search.trim().toLowerCase();
    if (q) filtered = filtered.filter((c) => c.code.toLowerCase().includes(q));
    return filtered;
  }, [coupons, fetchedAt, statusTab, search]);

  const pageSignature = `${statusTab}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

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

  // Patches the one changed row from the server's own response rather
  // than refetching the whole list — cheaper, and (per react-hooks/purity)
  // calling `load()`'s Date.now() from a handler invoked inside a mapped
  // table/card row trips the compiler's purity check even though the
  // call itself is only ever reached from a real click, never render.
  async function handleToggleActive(coupon: Coupon) {
    setBusyId(coupon.id);
    try {
      const updated = await updateCoupon(coupon.id, { is_active: !coupon.is_active });
      setCoupons((prev) => prev?.map((c) => (c.id === updated.id ? updated : c)) ?? prev);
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
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total coupons" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Active" value={kpis ? String(kpis.active) : "…"} />
        <StatCard label="Expired" value={kpis ? String(kpis.expired) : "…"} />
        <StatCard label="Total redemptions" value={kpis ? String(kpis.redemptions) : "…"} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 rounded-md border border-line bg-surface p-1">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusTab(tab)}
              className={`rounded px-3 py-1.5 text-xs font-medium ${
                statusTab === tab ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
              }`}
            >
              {tab === "all" ? "All" : STATUS_LABEL[tab]}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by code…"
            className="w-56 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
          />
          <button
            type="button"
            onClick={() => setIsCreating((v) => !v)}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink"
          >
            {isCreating ? "Cancel" : "+ New coupon"}
          </button>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      {isCreating && (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <div className="flex flex-wrap gap-2">
            <input
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })}
              placeholder="Code (e.g. DIWALI200)"
              className="min-w-[160px] flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm font-mono"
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
          <div className="flex flex-wrap gap-2">
            <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
              Min order value (optional)
              <input
                type="number"
                min={0}
                value={form.min_order_value ?? ""}
                onChange={(e) => setForm({ ...form, min_order_value: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-3 py-2"
              />
            </label>
            <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
              Expires (optional)
              <input
                type="date"
                value={form.expires_at ? form.expires_at.slice(0, 10) : ""}
                onChange={(e) => setForm({ ...form, expires_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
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
                onChange={(e) => setForm({ ...form, usage_limit: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-3 py-2"
              />
            </label>
            <label className="flex min-w-[160px] flex-1 flex-col gap-1.5 text-sm text-ink">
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
            <button
              type="button"
              onClick={handleCreate}
              disabled={isSaving || !form.code || !form.value}
              className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
            >
              {isSaving ? "Creating…" : "Create coupon"}
            </button>
          </div>
        </div>
      )}

      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No coupons match this filter.</p>}

      {rows && rows.length > 0 && fetchedAt != null && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per coupon reads better
              there. sm and up: the table. Same real data either way. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {pageRows.map((coupon) => (
              <CouponCard key={coupon.id} coupon={coupon} status={deriveStatus(coupon, fetchedAt)} busy={busyId === coupon.id} onToggleActive={() => handleToggleActive(coupon)} />
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Code</th>
                  <th className="px-4 py-3 font-medium">Discount</th>
                  <th className="px-4 py-3 font-medium">Min order</th>
                  <th className="px-4 py-3 font-medium">Usage</th>
                  <th className="px-4 py-3 font-medium">Expires</th>
                  <th className="px-4 py-3 font-medium">Created</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map((coupon) => {
                  const status = deriveStatus(coupon, fetchedAt);
                  return (
                    <tr key={coupon.id} className="border-b border-line last:border-0">
                      <td className="px-4 py-3 font-mono text-ink">{coupon.code}</td>
                      <td className="px-4 py-3 text-ink">{discountLabel(coupon)}</td>
                      <td className="px-4 py-3 text-ink-soft">{coupon.min_order_value != null ? INR.format(coupon.min_order_value) : "—"}</td>
                      <td className="px-4 py-3 text-ink-soft">
                        {coupon.used_count}
                        {coupon.usage_limit != null ? ` / ${coupon.usage_limit}` : ""}
                        <span className="text-xs"> · {coupon.per_user_limit}/customer</span>
                      </td>
                      <td className="px-4 py-3 text-ink-soft">
                        {coupon.expires_at ? new Date(coupon.expires_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "No expiry"}
                      </td>
                      <td className="px-4 py-3 text-ink-soft">
                        {new Date(coupon.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                      </td>
                      <td className="px-4 py-3">
                        <button
                          type="button"
                          onClick={() => handleToggleActive(coupon)}
                          disabled={busyId === coupon.id}
                          className={`rounded-full px-2.5 py-1 text-xs font-medium disabled:opacity-50 ${STATUS_STYLE[status]}`}
                          title={coupon.is_active ? "Disable this coupon" : "Enable this coupon"}
                        >
                          {STATUS_LABEL[status]}
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function CouponCard({
  coupon,
  status,
  busy,
  onToggleActive,
}: {
  coupon: Coupon;
  status: DerivedStatus;
  busy: boolean;
  onToggleActive: () => void;
}) {
  return (
    <li className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-mono text-ink">{coupon.code}</span>
        <button
          type="button"
          onClick={onToggleActive}
          disabled={busy}
          className={`rounded-full px-2.5 py-1 text-xs font-medium disabled:opacity-50 ${STATUS_STYLE[status]}`}
        >
          {STATUS_LABEL[status]}
        </button>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-ink-soft">
        <span>{discountLabel(coupon)} off</span>
        {coupon.min_order_value != null && <span>min order {INR.format(coupon.min_order_value)}</span>}
        <span>
          used {coupon.used_count}
          {coupon.usage_limit != null ? ` / ${coupon.usage_limit}` : ""}
        </span>
        <span>{coupon.per_user_limit}/customer</span>
        <span>{coupon.expires_at ? `expires ${new Date(coupon.expires_at).toLocaleDateString("en-IN")}` : "no expiry"}</span>
      </div>
    </li>
  );
}
