"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { DonutChart } from "@/components/admin/DonutChart";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { WeeklyLineChart } from "@/components/admin/WeeklyLineChart";
import { createCoupon, getCouponAnalytics, listCoupons, updateCoupon } from "@/lib/api/admin-coupons";
import type { Coupon, CouponAnalytics, CouponCreateInput, CouponUpdateInput, DiscountType } from "@/lib/api/admin-coupons";
import { flattenCategoryTree, getCategoryTree, listAdminProducts } from "@/lib/api/admin-catalog";
import type { Category, ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

// Design reference: a user-provided screenshot of a multi-platform
// loyalty/fintech admin's "Coupon" screen (platforms like "Al Rajhi",
// "BenefitPay"). Real, honest adaptations agreed with the user up front
// (via AskUserQuestion) rather than assumed:
//   - No "platform" concept exists in this single-storefront store, so
//     every platform-specific element (chips, the "All Platform" filter,
//     the "Top Platform" KPI, the Platform Distribution donut) is
//     dropped rather than faked.
//   - "Revenue Impact" is rebuilt as a real "Total Discount Given" —
//     summed from the real Order.discount on every order that actually
//     redeemed a coupon (coupons/service.py::get_coupon_analytics),
//     not a guessed percentage of face value.
//   - "Top Platform" becomes "Top Coupon" — the single real
//     most-redeemed code.
//   - The Platform Distribution donut becomes a real Discount Type
//     distribution (flat vs percent, by redemption count).
//   - The kebab menu's Delete is dropped — there is no delete endpoint,
//     and a coupon is tied to real redemption/order history, so removing
//     one isn't safe to add lightly. Edit is real: the backend already
//     accepted updates to min order value/expiry/usage limits/
//     per-customer limit, just never exposed from this UI before.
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
const STATUS_FILTER_OPTIONS: (DerivedStatus | "all")[] = ["all", "active", "expired", "disabled"];
const TREND_DAY_OPTIONS = [7, 30] as const;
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

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

// Beyond ~10 points the line chart's per-point x-axis labels overlap —
// thin them out rather than render illegible text; every real data point
// still plots, just not every one gets its own label.
function trendPoints(trend: CouponAnalytics["redemption_trend"]): { label: string; value: number }[] {
  const showEvery = trend.length > 10 ? Math.ceil(trend.length / 8) : 1;
  return trend.map((p, i) => ({
    label: i % showEvery === 0 ? new Date(p.date).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "",
    value: p.redemptions,
  }));
}

// require_any_staff on the backend, unlike the rest of F10 — a discount
// code is catalog/marketing upkeep, not a financial control.
export default function CouponsPage() {
  const [statusFilter, setStatusFilter] = useState<DerivedStatus | "all">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const [coupons, setCoupons] = useState<Coupon[] | null>(null);
  // The cutoff "expired" is measured against — captured once per real
  // fetch rather than called as Date.now() inside a render-time useMemo
  // (react-hooks/purity rejects an impure call there).
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [form, setForm] = useState<CouponCreateInput>(emptyForm());
  const [isSaving, setIsSaving] = useState(false);

  const [categories, setCategories] = useState<{ node: Category; depth: number }[]>([]);
  const [products, setProducts] = useState<ProductAdmin[]>([]);

  const [trendDays, setTrendDays] = useState<7 | 30>(7);
  const [analytics, setAnalytics] = useState<CouponAnalytics | null>(null);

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

  useEffect(() => {
    getCouponAnalytics(trendDays)
      .then(setAnalytics)
      .catch(() => {});
  }, [trendDays]);

  const kpis = useMemo(() => {
    if (!coupons || fetchedAt == null) return null;
    const statuses = coupons.map((c) => deriveStatus(c, fetchedAt));
    return {
      active: statuses.filter((s) => s === "active").length,
      redemptions: coupons.reduce((sum, c) => sum + c.used_count, 0),
    };
  }, [coupons, fetchedAt]);

  const rows = useMemo(() => {
    if (!coupons || fetchedAt == null) return null;
    let filtered =
      statusFilter === "all" ? coupons : coupons.filter((c) => deriveStatus(c, fetchedAt) === statusFilter);
    const q = search.trim().toLowerCase();
    if (q) filtered = filtered.filter((c) => c.code.toLowerCase().includes(q));
    return filtered;
  }, [coupons, fetchedAt, statusFilter, search]);

  const pageSignature = `${statusFilter}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];
  const pageRowIds = pageRows.map((c) => c.id);
  const allOnPageSelected = pageRowIds.length > 0 && pageRowIds.every((id) => selectedIds.has(id));

  function toggleRow(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }
  function toggleAllOnPage() {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (allOnPageSelected) pageRowIds.forEach((id) => next.delete(id));
      else pageRowIds.forEach((id) => next.add(id));
      return next;
    });
  }

  // Patches the one changed row from the server's own response rather
  // than refetching the whole list — cheaper, and (per react-hooks/purity)
  // calling a same-scope reload function that itself calls Date.now() from
  // a handler invoked inside a mapped table/card row trips the compiler's
  // purity check even though the call is only ever reached from a real
  // click, never render (see F28's architecture notes for the repro).
  function patchCoupon(updated: Coupon) {
    setCoupons((prev) => prev?.map((c) => (c.id === updated.id ? updated : c)) ?? prev);
  }

  async function handleCreate() {
    setIsSaving(true);
    setError(null);
    try {
      const created = await createCoupon(form);
      setCoupons((prev) => (prev ? [created, ...prev] : [created]));
      setForm(emptyForm());
      setIsCreating(false);
    } catch (err) {
      setError(errorMessage(err, "Could not create this coupon — check the code isn't already taken."));
    } finally {
      setIsSaving(false);
    }
  }

  // Exports whatever's checked, or — with nothing checked — every row
  // currently matching the filter/search (not just this page). Same
  // client-side pattern as the Orders/Reviews pages' own CSV export; no
  // backend export endpoint exists for coupons.
  function handleExport() {
    if (!rows || rows.length === 0 || fetchedAt == null) return;
    const exportRows = selectedIds.size > 0 ? rows.filter((c) => selectedIds.has(c.id)) : rows;
    const header = ["Code", "Discount Type", "Value", "Min Order Value", "Usage Limit", "Used Count", "Per Customer Limit", "Expires At", "Created At", "Status"];
    const csvRows = exportRows.map((c) => [
      c.code,
      c.discount_type,
      String(c.value),
      c.min_order_value != null ? String(c.min_order_value) : "",
      c.usage_limit != null ? String(c.usage_limit) : "",
      String(c.used_count),
      String(c.per_user_limit),
      c.expires_at ?? "",
      c.created_at,
      STATUS_LABEL[deriveStatus(c, fetchedAt)],
    ]);
    const csv = [header, ...csvRows].map((row) => row.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `coupons-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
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

  const flatDonutTotal = analytics ? analytics.discount_type_breakdown.reduce((sum, b) => sum + b.redemptions, 0) : 0;

  return (
    // No page-level <h1> — the admin topbar already shows "Coupons" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="flex justify-end">
        <button
          type="button"
          onClick={() => setIsCreating((v) => !v)}
          className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink"
        >
          {isCreating ? "Cancel" : "+ Create New Coupon"}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Active Coupons" value={kpis ? String(kpis.active) : "…"} />
        <StatCard label="Total Redemptions" value={kpis ? String(kpis.redemptions) : "…"} />
        <StatCard label="Total Discount Given" value={analytics ? INR.format(analytics.total_discount_given) : "…"} />
        <StatCard
          label="Top Coupon"
          value={analytics ? (analytics.top_coupon ? `${analytics.top_coupon.code} · ${analytics.top_coupon.redemptions}×` : "—") : "…"}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface p-4">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-medium text-ink">Redemption Trends</h2>
            <div className="flex gap-1 rounded-md border border-line p-0.5">
              {TREND_DAY_OPTIONS.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => setTrendDays(d)}
                  className={`rounded px-2.5 py-1 text-xs font-medium ${
                    trendDays === d ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
                  }`}
                >
                  Last {d} days
                </button>
              ))}
            </div>
          </div>
          {analytics ? <WeeklyLineChart points={trendPoints(analytics.redemption_trend)} /> : <p className="text-sm text-ink-soft">Loading…</p>}
        </div>

        <div className="rounded-lg border border-line bg-surface p-4">
          <h2 className="mb-4 text-sm font-medium text-ink">Redemptions by Discount Type</h2>
          {analytics ? (
            flatDonutTotal === 0 ? (
              <p className="text-sm text-ink-soft">No redemptions yet.</p>
            ) : (
              <DonutChart
                centerLabel="Redemptions"
                centerValue={String(flatDonutTotal)}
                segments={[
                  {
                    label: "Flat ₹",
                    value: analytics.discount_type_breakdown.find((b) => b.discount_type === "flat")?.redemptions ?? 0,
                    color: "var(--color-accent)",
                  },
                  {
                    label: "Percent %",
                    value: analytics.discount_type_breakdown.find((b) => b.discount_type === "percent")?.redemptions ?? 0,
                    color: "var(--color-good)",
                  },
                ]}
              />
            )
          ) : (
            <p className="text-sm text-ink-soft">Loading…</p>
          )}
        </div>
      </div>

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

      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-ink">Coupons</h2>
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search coupons…"
              className="w-48 rounded-md border border-line bg-bg px-3 py-1.5 text-sm"
            />
            <button
              type="button"
              onClick={handleExport}
              disabled={!rows || rows.length === 0}
              className="flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent disabled:opacity-40"
            >
              <DownloadIcon />
              {selectedIds.size > 0 ? `Export (${selectedIds.size})` : "Export"}
            </button>
            <details className="relative">
              <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-md border border-line bg-bg px-3 py-1.5 text-sm text-ink hover:border-accent [&::-webkit-details-marker]:hidden">
                <FilterIcon /> {statusFilter === "all" ? "Filter" : STATUS_LABEL[statusFilter]}
              </summary>
              <div className="absolute right-0 z-20 mt-2 w-40 rounded-lg border border-line bg-surface p-1 shadow-lg">
                {STATUS_FILTER_OPTIONS.map((opt) => (
                  <button
                    key={opt}
                    type="button"
                    onClick={() => setStatusFilter(opt)}
                    className={`block w-full rounded-md px-3 py-1.5 text-left text-sm hover:bg-bg ${
                      statusFilter === opt ? "font-medium text-accent" : "text-ink"
                    }`}
                  >
                    {opt === "all" ? "All" : STATUS_LABEL[opt]}
                  </button>
                ))}
              </div>
            </details>
          </div>
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}
        {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
        {rows?.length === 0 && <p className="text-sm text-ink-soft">No coupons match this filter.</p>}

        {rows && rows.length > 0 && fetchedAt != null && (
          <>
            {/* Below sm: a real table doesn't fit a phone screen without
                horizontal scrolling — a card per coupon reads better
                there (no select checkboxes on this smaller view). sm and
                up: the table, matching the reference screenshot. */}
            <ul className="flex flex-col gap-2 sm:hidden">
              {pageRows.map((coupon) => (
                <CouponCard key={coupon.id} coupon={coupon} status={deriveStatus(coupon, fetchedAt)} onSaved={patchCoupon} />
              ))}
            </ul>

            <div className="hidden overflow-x-auto sm:block">
              <table className="w-full min-w-[900px] text-left text-sm">
                <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                  <tr>
                    <th className="w-10 px-4 py-3">
                      <input type="checkbox" checked={allOnPageSelected} onChange={toggleAllOnPage} className="h-4 w-4 rounded border-line" />
                    </th>
                    <th className="px-4 py-3 font-medium">Code</th>
                    <th className="px-4 py-3 font-medium">Discount</th>
                    <th className="px-4 py-3 font-medium">Min order</th>
                    <th className="px-4 py-3 font-medium">Usage</th>
                    <th className="px-4 py-3 font-medium">Expires</th>
                    <th className="px-4 py-3 font-medium">Created</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="w-10 px-4 py-3" />
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((coupon) => {
                    const status = deriveStatus(coupon, fetchedAt);
                    return (
                      <tr key={coupon.id} className={`border-b border-line last:border-0 ${selectedIds.has(coupon.id) ? "bg-accent/5" : ""}`}>
                        <td className="px-4 py-3">
                          <input type="checkbox" checked={selectedIds.has(coupon.id)} onChange={() => toggleRow(coupon.id)} className="h-4 w-4 rounded border-line" />
                        </td>
                        <td className="px-4 py-3 font-mono text-ink">{coupon.code}</td>
                        <td className="px-4 py-3 text-ink">{discountLabel(coupon)}</td>
                        <td className="px-4 py-3 text-ink-soft">{coupon.min_order_value != null ? INR.format(coupon.min_order_value) : "—"}</td>
                        <td className="px-4 py-3">
                          <UsageCell coupon={coupon} />
                        </td>
                        <td className="px-4 py-3 text-ink-soft">
                          {coupon.expires_at ? new Date(coupon.expires_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "No expiry"}
                        </td>
                        <td className="px-4 py-3 text-ink-soft">
                          {new Date(coupon.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                        </td>
                        <td className="px-4 py-3">
                          <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[status]}`}>
                            {STATUS_LABEL[status]}
                          </span>
                        </td>
                        <td className="px-4 py-3">
                          <CouponRowMenu coupon={coupon} onSaved={patchCoupon} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
          </>
        )}
      </div>
    </div>
  );
}

function UsageCell({ coupon }: { coupon: Coupon }) {
  if (coupon.usage_limit == null) {
    return <span className="text-ink-soft">{coupon.used_count} · No limit</span>;
  }
  const pct = Math.min(100, (coupon.used_count / coupon.usage_limit) * 100);
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs text-ink-soft">
        {coupon.used_count}/{coupon.usage_limit}
      </span>
    </div>
  );
}

function CouponCard({ coupon, status, onSaved }: { coupon: Coupon; status: DerivedStatus; onSaved: (updated: Coupon) => void }) {
  return (
    <li className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <span className="font-mono text-ink">{coupon.code}</span>
        <div className="flex items-center gap-2">
          <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[status]}`}>{STATUS_LABEL[status]}</span>
          <CouponRowMenu coupon={coupon} onSaved={onSaved} />
        </div>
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

type EditFormState = Pick<CouponUpdateInput, "min_order_value" | "expires_at" | "usage_limit" | "per_user_limit">;

function editFormFor(coupon: Coupon): EditFormState {
  return {
    min_order_value: coupon.min_order_value,
    expires_at: coupon.expires_at,
    usage_limit: coupon.usage_limit,
    per_user_limit: coupon.per_user_limit,
  };
}

// Real Active toggle + a real Edit form (the backend already accepted
// updates to these fields via CouponUpdateIn — this just exposes it) in
// place of the reference's Active/Edit/Delete kebab menu. No Delete:
// there is no delete endpoint, and a coupon is tied to real
// redemption/order history, so removing one outright isn't safe to add
// as a UI shortcut.
function CouponRowMenu({ coupon, onSaved }: { coupon: Coupon; onSaved: (updated: Coupon) => void }) {
  const detailsRef = useRef<HTMLDetailsElement>(null);
  const [mode, setMode] = useState<"menu" | "edit">("menu");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editForm, setEditForm] = useState<EditFormState>(() => editFormFor(coupon));

  function openEdit() {
    setEditForm(editFormFor(coupon));
    setError(null);
    setMode("edit");
  }

  async function handleToggleActive() {
    setBusy(true);
    setError(null);
    try {
      const updated = await updateCoupon(coupon.id, { is_active: !coupon.is_active });
      onSaved(updated);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveEdit() {
    setBusy(true);
    setError(null);
    try {
      const updated = await updateCoupon(coupon.id, editForm);
      onSaved(updated);
      setMode("menu");
      if (detailsRef.current) detailsRef.current.open = false;
    } catch (err) {
      setError(errorMessage(err, "Could not save these changes."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details
      ref={detailsRef}
      className="relative"
      onToggle={(e) => {
        if (!(e.target as HTMLDetailsElement).open) setMode("menu");
      }}
    >
      <summary className="flex h-7 w-7 cursor-pointer list-none items-center justify-center rounded-md text-ink-soft hover:bg-bg [&::-webkit-details-marker]:hidden">
        <MoreIcon />
      </summary>
      <div className="absolute right-0 z-20 mt-1 w-64 rounded-lg border border-line bg-surface p-3 text-sm shadow-lg">
        {mode === "menu" ? (
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between gap-2 px-1 py-1.5">
              <span className="text-ink">Active</span>
              <ToggleSwitch checked={coupon.is_active} onChange={handleToggleActive} disabled={busy} label={`Toggle ${coupon.code} active`} />
            </div>
            <button type="button" onClick={openEdit} className="rounded-md px-2 py-1.5 text-left text-ink hover:bg-bg">
              Edit
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Min order value
              <input
                type="number"
                min={0}
                value={editForm.min_order_value ?? ""}
                onChange={(e) => setEditForm({ ...editForm, min_order_value: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Expires
              <input
                type="date"
                value={editForm.expires_at ? editForm.expires_at.slice(0, 10) : ""}
                onChange={(e) => setEditForm({ ...editForm, expires_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Usage limit
              <input
                type="number"
                min={1}
                value={editForm.usage_limit ?? ""}
                onChange={(e) => setEditForm({ ...editForm, usage_limit: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Per-customer limit
              <input
                type="number"
                min={1}
                value={editForm.per_user_limit ?? 1}
                onChange={(e) => setEditForm({ ...editForm, per_user_limit: Number(e.target.value) })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <div className="flex gap-2 pt-1">
              <button
                type="button"
                onClick={handleSaveEdit}
                disabled={busy}
                className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50"
              >
                {busy ? "Saving…" : "Save"}
              </button>
              <button type="button" onClick={() => setMode("menu")} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
                Cancel
              </button>
            </div>
          </div>
        )}
        {error && <p className="mt-2 text-xs text-danger">{error}</p>}
      </div>
    </details>
  );
}

function ToggleSwitch({ checked, onChange, disabled, label }: { checked: boolean; onChange: () => void; disabled?: boolean; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={onChange}
      disabled={disabled}
      className={`relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50 ${checked ? "bg-accent" : "bg-line"}`}
    >
      <span
        className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-transform ${checked ? "translate-x-4" : "translate-x-0.5"}`}
      />
    </button>
  );
}

function DownloadIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 3v12" />
      <path d="M7 10l5 5 5-5" />
      <path d="M4 21h16" />
    </svg>
  );
}

function FilterIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M4 5h16l-6 8v6l-4-2v-4L4 5z" />
    </svg>
  );
}

function MoreIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
      <circle cx="12" cy="5" r="1.6" />
      <circle cx="12" cy="12" r="1.6" />
      <circle cx="12" cy="19" r="1.6" />
    </svg>
  );
}
