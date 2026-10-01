"use client";

import { Pagination } from "@/components/admin/Pagination";
import type { Coupon } from "@/lib/api/admin-coupons";
import { CouponCard } from "./CouponCard";
import { CouponRowMenu } from "./CouponRowMenu";
import { INR, PAGE_SIZE, STATUS_FILTER_OPTIONS, STATUS_LABEL, STATUS_STYLE, deriveStatus, discountLabel, type DerivedStatus } from "./coupon-utils";
import { DownloadIcon, FilterIcon } from "./icons";
import { UsageCell } from "./UsageCell";

/** Search, export, status filter, the table (cards below `sm`) and paging. */
export function CouponsTable({
  rows,
  pageRows,
  fetchedAt,
  error,
  search,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  selectedIds,
  allOnPageSelected,
  onToggleRow,
  onToggleAllOnPage,
  onExport,
  onCouponSaved,
  page,
  totalPages,
  onPageChange,
}: {
  rows: Coupon[] | null;
  pageRows: Coupon[];
  fetchedAt: number | null;
  error: string | null;
  search: string;
  onSearchChange: (value: string) => void;
  statusFilter: DerivedStatus | "all";
  onStatusFilterChange: (value: DerivedStatus | "all") => void;
  selectedIds: Set<string>;
  allOnPageSelected: boolean;
  onToggleRow: (id: string) => void;
  onToggleAllOnPage: () => void;
  onExport: () => void;
  onCouponSaved: (updated: Coupon) => void;
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
}) {
  return (
    <div className="rounded-lg border border-line bg-surface p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-medium text-ink">Coupons</h2>
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search coupons…"
            className="w-48 rounded-md border border-line bg-bg px-3 py-1.5 text-sm"
          />
          <button
            type="button"
            onClick={onExport}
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
                  onClick={() => onStatusFilterChange(opt)}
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
              <CouponCard key={coupon.id} coupon={coupon} status={deriveStatus(coupon, fetchedAt)} onSaved={onCouponSaved} />
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <input type="checkbox" aria-label="Select all coupons on this page" checked={allOnPageSelected} onChange={onToggleAllOnPage} className="h-4 w-4 rounded border-line" />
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
                        <input type="checkbox" aria-label={`Select coupon ${coupon.code}`} checked={selectedIds.has(coupon.id)} onChange={() => onToggleRow(coupon.id)} className="h-4 w-4 rounded border-line" />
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
                        <CouponRowMenu coupon={coupon} onSaved={onCouponSaved} />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={onPageChange} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </>
      )}
    </div>
  );
}
