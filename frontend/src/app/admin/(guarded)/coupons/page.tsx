"use client";

import { useEffect, useMemo, useState } from "react";
import { CouponAnalyticsPanels } from "@/components/admin/coupons/CouponAnalyticsPanels";
import { CouponsTable } from "@/components/admin/coupons/CouponsTable";
import { CreateCouponForm } from "@/components/admin/coupons/CreateCouponForm";
import { PAGE_SIZE, STATUS_LABEL, deriveStatus, emptyForm, type DerivedStatus } from "@/components/admin/coupons/coupon-utils";
import { createCoupon, getCouponAnalytics, listCoupons } from "@/lib/api/admin-coupons";
import type { Coupon, CouponAnalytics, CouponCreateInput } from "@/lib/api/admin-coupons";
import { flattenCategoryTree, getCategoryTree, listAdminProducts } from "@/lib/api/admin-catalog";
import type { Category, ProductAdmin } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";
import { csvCell } from "@/lib/csv";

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

      <CouponAnalyticsPanels kpis={kpis} analytics={analytics} trendDays={trendDays} onTrendDaysChange={setTrendDays} />

      {isCreating && (
        <CreateCouponForm form={form} onChange={setForm} categories={categories} products={products} isSaving={isSaving} onSubmit={handleCreate} />
      )}

      <CouponsTable
        rows={rows}
        pageRows={pageRows}
        fetchedAt={fetchedAt}
        error={error}
        search={search}
        onSearchChange={setSearch}
        statusFilter={statusFilter}
        onStatusFilterChange={setStatusFilter}
        selectedIds={selectedIds}
        allOnPageSelected={allOnPageSelected}
        onToggleRow={toggleRow}
        onToggleAllOnPage={toggleAllOnPage}
        onExport={handleExport}
        onCouponSaved={patchCoupon}
        page={page}
        totalPages={totalPages}
        onPageChange={setPage}
      />
    </div>
  );
}
