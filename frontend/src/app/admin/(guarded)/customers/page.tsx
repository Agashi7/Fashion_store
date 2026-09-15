"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { StatCard } from "@/components/admin/StatCard";
import { WeeklyLineChart } from "@/components/admin/WeeklyLineChart";
import { getCustomerOverview } from "@/lib/api/admin-analytics";
import type { CustomerOverview } from "@/lib/api/admin-analytics";
import { listCustomers } from "@/lib/api/admin-customers";
import type { CustomerListItem } from "@/lib/api/admin-customers";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

const PAGE_SIZE = 10;
const DAY_LABEL = new Intl.DateTimeFormat("en-IN", { weekday: "short" });

type OverviewMetric = "active_customers" | "repeat_customers" | "visitors";

// Real, derived from actual order activity — never the design reference's
// fabricated "VIP" tier, which nothing in this backend tracks.
function customerStatus(c: CustomerListItem): { label: string; className: string } {
  if (c.is_guest) return { label: "Guest", className: "text-ink-soft" };
  if (c.order_count > 0) return { label: "Active", className: "text-good" };
  return { label: "Inactive", className: "text-danger" };
}

export default function CustomersPage() {
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [customers, setCustomers] = useState<CustomerListItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);

  const [overview, setOverview] = useState<CustomerOverview | null>(null);
  const [overviewError, setOverviewError] = useState<string | null>(null);
  const [metric, setMetric] = useState<OverviewMetric>("active_customers");

  // A new search invalidates the current page — adjusted here, at render
  // time, rather than in its own effect (which would fire the fetch
  // effect below twice: once for the stale page, once for page 0).
  const [pagedForSearch, setPagedForSearch] = useState(search);
  if (pagedForSearch !== search) {
    setPagedForSearch(search);
    setPage(0);
  }

  useEffect(() => {
    listCustomers({ search: search || undefined, limit: PAGE_SIZE, offset: page * PAGE_SIZE })
      .then(({ items, total }) => {
        setCustomers(items);
        setTotal(total);
      })
      .catch((err) => setError(errorMessage(err)));
  }, [search, page]);

  useEffect(() => {
    getCustomerOverview(7)
      .then(setOverview)
      .catch((err) => setOverviewError(errorMessage(err)));
  }, []);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const chartPoints = useMemo(
    () =>
      overview?.daily.map((d) => ({
        label: DAY_LABEL.format(new Date(`${d.date}T00:00:00`)),
        value: d[metric],
      })) ?? [],
    [overview, metric],
  );

  return (
    // No page-level <h1> — the admin topbar already shows "Customers" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-6">

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard
          label="Total customers"
          value={overview ? String(overview.total_customers) : "…"}
          changePercent={overview?.total_customers_change_percent}
        />
        <StatCard
          label="New customers (7 days)"
          value={overview ? String(overview.new_customers_period) : "…"}
          changePercent={overview?.new_customers_change_percent}
        />
        <StatCard
          label="Shop visitors (7 days)"
          value={overview ? String(overview.unique_visitors_period) : "…"}
          changePercent={overview?.unique_visitors_change_percent}
        />
      </div>

      {/* The design's own "Visitor" / "Conversion Rate" tiles, but with
          real numbers behind them now — see lib/analytics/track.ts and
          backend app/modules/analytics for how a visit/order-placed
          event actually gets here. All zero until real traffic happens
          (a fresh install, or this sandbox), rather than a fabricated
          starting number. */}
      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-medium text-ink">Customer overview</h2>
          {overviewError && <span className="text-xs text-danger">{overviewError}</span>}
        </div>

        {overview && (
          <>
            <div className="mb-5 flex flex-wrap gap-6">
              <OverviewTab
                label="Active customers"
                value={overview.daily.reduce((sum, d) => sum + d.active_customers, 0)}
                active={metric === "active_customers"}
                onClick={() => setMetric("active_customers")}
              />
              <OverviewTab
                label="Repeat customers"
                value={overview.daily.reduce((sum, d) => sum + d.repeat_customers, 0)}
                active={metric === "repeat_customers"}
                onClick={() => setMetric("repeat_customers")}
              />
              <OverviewTab
                label="Shop visitors"
                value={overview.unique_visitors_period}
                active={metric === "visitors"}
                onClick={() => setMetric("visitors")}
              />
              <div className="flex flex-col gap-0.5">
                <span className="text-xl font-semibold text-ink">{overview.conversion_rate_period}%</span>
                <span className="text-xs text-ink-soft">Conversion rate</span>
              </div>
            </div>

            <WeeklyLineChart points={chartPoints} />
          </>
        )}
        {!overview && !overviewError && <p className="text-sm text-ink-soft">Loading…</p>}
      </div>

      <input
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="Search by name, phone, or email…"
        className="max-w-sm rounded-md border border-line bg-surface px-3 py-2 text-sm"
      />

      {error && <p className="text-sm text-danger">{error}</p>}
      {customers === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {customers?.length === 0 && <p className="text-sm text-ink-soft">No customers match this search.</p>}

      {customers && customers.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a 6-column table doesn't fit a phone screen without
              horizontal scrolling — a card per customer reads better
              there. sm and up: the table, unchanged. Same real data
              either way, including the honest shortened-id/status logic
              from the table view below. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {customers.map((customer) => {
              const status = customerStatus(customer);
              return (
                <li key={customer.id}>
                  <Link
                    href={`/admin/customers/${customer.id}`}
                    className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm hover:border-accent"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-ink">{customer.name ?? "—"}</span>
                      <span className={`inline-flex items-center gap-1.5 text-xs font-medium ${status.className}`}>
                        <span className="h-1.5 w-1.5 rounded-full bg-current" />
                        {status.label}
                      </span>
                    </div>
                    <span className="font-mono text-xs text-ink-soft">#{customer.id.slice(0, 8).toUpperCase()}</span>
                    <span className="text-xs text-ink-soft">{customer.phone}</span>
                    <div className="flex items-center justify-between gap-2 text-xs text-ink-soft">
                      <span>{customer.order_count} orders</span>
                      <span className="font-medium text-ink">{formatInr(customer.lifetime_value)}</span>
                    </div>
                  </Link>
                </li>
              );
            })}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Customer ID</th>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="px-4 py-3 font-medium">Phone</th>
                  <th className="px-4 py-3 font-medium">Order Count</th>
                  <th className="px-4 py-3 font-medium">Total Spend</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium"></th>
                </tr>
              </thead>
              <tbody>
                {customers.map((customer) => {
                  const status = customerStatus(customer);
                  return (
                    <tr key={customer.id} className="border-b border-line last:border-0">
                      {/* A real (shortened) id, not the design's fabricated
                          sequential #CUST001 — this backend has never
                          assigned customers a sequential number. */}
                      <td className="px-4 py-3 font-mono text-xs text-ink-soft">#{customer.id.slice(0, 8).toUpperCase()}</td>
                      <td className="px-4 py-3 text-ink">{customer.name ?? "—"}</td>
                      <td className="px-4 py-3 text-ink-soft">{customer.phone}</td>
                      <td className="px-4 py-3 text-ink-soft">{customer.order_count}</td>
                      <td className="px-4 py-3 text-ink-soft">{formatInr(customer.lifetime_value)}</td>
                      <td className="px-4 py-3">
                        <span className={`inline-flex items-center gap-1.5 text-xs font-medium ${status.className}`}>
                          <span className="h-1.5 w-1.5 rounded-full bg-current" />
                          {status.label}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link href={`/admin/customers/${customer.id}`} className="text-xs text-accent underline">
                          View →
                        </Link>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} />
        </div>
      )}
    </div>
  );
}

function OverviewTab({
  label,
  value,
  active,
  onClick,
}: {
  label: string;
  value: number;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`flex flex-col gap-0.5 border-b-2 pb-1 text-left ${active ? "border-accent" : "border-transparent"}`}
    >
      <span className="text-xl font-semibold text-ink">{value.toLocaleString("en-IN")}</span>
      <span className="text-xs text-ink-soft">{label}</span>
    </button>
  );
}

function Pagination({ page, totalPages, onChange }: { page: number; totalPages: number; onChange: (page: number) => void }) {
  // Current ± 2, plus first/last with an ellipsis between when they'd
  // otherwise be far from the visible range.
  const visible = new Set<number>();
  for (let p = Math.max(0, page - 2); p <= Math.min(totalPages - 1, page + 2); p++) visible.add(p);
  visible.add(0);
  visible.add(totalPages - 1);
  const pages = Array.from(visible).sort((a, b) => a - b);

  return (
    <div className="flex items-center justify-between gap-2 border-t border-line px-4 py-3">
      <button
        type="button"
        onClick={() => onChange(Math.max(0, page - 1))}
        disabled={page === 0}
        className="rounded-md border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-40"
      >
        ← Previous
      </button>
      <div className="flex items-center gap-1">
        {pages.map((p, i) => (
          <span key={p} className="flex items-center gap-1">
            {i > 0 && pages[i - 1] !== p - 1 && <span className="px-1 text-xs text-ink-soft">…</span>}
            <button
              type="button"
              onClick={() => onChange(p)}
              className={`h-7 w-7 rounded-md text-xs ${p === page ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-bg"}`}
            >
              {p + 1}
            </button>
          </span>
        ))}
      </div>
      <button
        type="button"
        onClick={() => onChange(Math.min(totalPages - 1, page + 1))}
        disabled={page >= totalPages - 1}
        className="rounded-md border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-40"
      >
        Next →
      </button>
    </div>
  );
}
