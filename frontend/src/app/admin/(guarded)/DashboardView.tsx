"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import type { Staff } from "@/lib/api/staff";
import { useStaffStore } from "@/store/staff-store";
import { OrderStatusPill } from "@/components/admin/OrderStatusPill";
import { StatCard } from "@/components/admin/StatCard";
import { WeeklyLineChart } from "@/components/admin/WeeklyLineChart";
import { getDashboardSummary } from "@/lib/api/dashboard";
import type { DashboardSummary } from "@/lib/api/dashboard";
import { listAdminOrders } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

// Pinned timezones: these components render on the server too, and a viewer-
// local format would differ between server and browser (hydration mismatch).
const DAY_LABEL = new Intl.DateTimeFormat("en-IN", { weekday: "short", timeZone: "UTC" });
const ORDER_DATE = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" });

// /reporting is require_owner, not require_any_staff (Module 13.1 carves
// financial reports out of the Staff role explicitly) — so this renders
// two different dashboards rather than one that 403s for half its
// audience: the owner gets the real summary, staff gets a fulfillment
// shortcut with a plain order count they *are* allowed to see.
export function DashboardView({
  initialStaff,
  initialSummary,
}: {
  initialStaff: Staff | null;
  initialSummary: DashboardSummary | null;
}) {
  const storeStaff = useStaffStore((state) => state.staff);
  const staff = storeStaff ?? initialStaff;

  if (!staff) return <p className="text-sm text-ink-soft">Loading…</p>;

  return staff.role === "owner" ? <OwnerDashboard initialSummary={initialSummary} /> : <StaffDashboard />;
}

type ChartMetric = "revenue" | "orders" | "new_customers";

const CHART_TABS: { key: ChartMetric; label: string }[] = [
  { key: "revenue", label: "Revenue" },
  { key: "orders", label: "Orders" },
  { key: "new_customers", label: "New customers" },
];

function OwnerDashboard({ initialSummary }: { initialSummary: DashboardSummary | null }) {
  const [summary, setSummary] = useState<DashboardSummary | null>(initialSummary);
  const [error, setError] = useState<string | null>(null);
  const [chartMetric, setChartMetric] = useState<ChartMetric>("revenue");

  useEffect(() => {
    if (initialSummary !== null) return; // server-rendered: already here
    getDashboardSummary()
      .then(setSummary)
      .catch((err) => setError(errorMessage(err)));
  }, [initialSummary]);

  const chartPoints = useMemo(
    () =>
      summary?.daily.map((d) => ({
        label: DAY_LABEL.format(new Date(`${d.date}T00:00:00Z`)),
        value: chartMetric === "revenue" ? Math.round(d.revenue) : d[chartMetric],
      })) ?? [],
    [summary, chartMetric],
  );

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!summary) return <p className="text-sm text-ink-soft">Loading…</p>;

  const maxStateRevenue = Math.max(1, ...summary.sales_by_state.map((s) => s.revenue));

  return (
    // No page-level <h1> here — the admin topbar (F20b's AdminTopBar,
    // driven by lib/admin/nav.ts's getPageTitle) already shows "Dashboard"
    // for this route; a second one directly below it just repeated the
    // same word.
    <div className="flex flex-col gap-6">
      {/* The redesigned dashboard's real 7-day headline figures — see
          backend reporting/service.py's F21 block. */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label="Revenue (7 days)" value={formatInr(summary.revenue_period)} changePercent={summary.revenue_change_percent} />
        <StatCard label="Orders (7 days)" value={String(summary.orders_period)} changePercent={summary.orders_change_percent} />
        <StatCard
          label="Cancelled (7 days)"
          value={String(summary.cancelled_orders_period)}
          changePercent={summary.cancelled_orders_change_percent}
        />
        <LiveVisitorsCard count={summary.active_visitors_last_30_min} />
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard label="Today's orders" value={String(summary.today_orders_count)} />
        <StatCard label="Today's revenue" value={formatInr(summary.today_revenue)} />
        <StatCard label="Pending to pack" value={String(summary.pending_to_pack_count)} href="/admin/orders?status=confirmed" />
      </div>

      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-ink">Report for this week</h2>
          <div className="flex gap-1 rounded-md border border-line p-0.5">
            {CHART_TABS.map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setChartMetric(tab.key)}
                className={`rounded px-2.5 py-1 text-xs font-medium ${
                  chartMetric === tab.key ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>
        <WeeklyLineChart points={chartPoints} />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {/* The reference dashboard's "Sales by Country" — adapted honestly:
            this store only ships within India, so a real delivery-state
            breakdown is the equivalent that's actually true here. */}
        <div className="rounded-lg border border-line bg-surface p-4">
          <h2 className="mb-3 text-sm font-medium text-ink">Sales by state (7 days)</h2>
          {summary.sales_by_state.length === 0 ? (
            <p className="text-sm text-ink-soft">No orders in the last 7 days.</p>
          ) : (
            <ul className="flex flex-col gap-3 text-sm">
              {summary.sales_by_state.map((row) => (
                <li key={row.state} className="flex flex-col gap-1">
                  <div className="flex justify-between">
                    <span className="text-ink">{row.state}</span>
                    <span className="text-ink-soft">
                      {row.order_count} orders · {formatInr(row.revenue)}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-bg">
                    <div
                      className="h-1.5 rounded-full bg-accent"
                      style={{ width: `${Math.max(4, (row.revenue / maxStateRevenue) * 100)}%` }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-line bg-surface p-4">
          <h2 className="mb-3 text-sm font-medium text-ink">Top selling</h2>
          {summary.top_selling_products.length === 0 ? (
            <p className="text-sm text-ink-soft">No sales yet.</p>
          ) : (
            <ul className="flex flex-col gap-2 text-sm">
              {summary.top_selling_products.map((p) => (
                <li key={p.product_id} className="flex justify-between">
                  <span className="text-ink">{p.product_name}</span>
                  <span className="text-ink-soft">
                    {p.units_sold} sold · {formatInr(p.revenue)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      <div className="rounded-lg border border-line bg-surface p-4">
        <h2 className="mb-3 text-sm font-medium text-ink">Low stock</h2>
        {summary.low_stock_variants.length === 0 ? (
          <p className="text-sm text-ink-soft">Nothing low on stock.</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {summary.low_stock_variants.map((v) => (
              <li key={v.variant_id} className="flex justify-between">
                <span className="text-ink">
                  {v.product_name} — {v.size}/{v.color}
                </span>
                <span className="font-medium text-warn">{v.stock_qty} left</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="rounded-lg border border-line bg-surface">
        <h2 className="px-4 pt-4 text-sm font-medium text-ink">Recent transactions</h2>
        {summary.recent_orders.length === 0 ? (
          <p className="px-4 pb-4 pt-2 text-sm text-ink-soft">No orders yet.</p>
        ) : (
          <>
            {/* Below sm: a real table just doesn't fit a phone screen without
                horizontal scrolling — a card per order reads better there.
                sm and up: the table, unchanged. Same real data either way. */}
            <ul className="mt-3 flex flex-col gap-2 p-3 sm:hidden">
              {summary.recent_orders.map((order) => (
                <li key={order.id}>
                  <Link
                    href={`/admin/orders/${order.id}`}
                    className="flex flex-col gap-1 rounded-lg border border-line p-3 text-sm hover:border-accent"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-ink">{order.customer_name}</span>
                      <span className="font-semibold text-ink">{formatInr(order.total)}</span>
                    </div>
                    <div className="flex items-center justify-between gap-2 text-xs text-ink-soft">
                      <span>{ORDER_DATE.format(new Date(order.created_at))}</span>
                      <OrderStatusPill status={order.status} />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>

            <div className="mt-3 hidden overflow-x-auto sm:block">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead className="border-y border-line bg-bg text-xs text-ink-soft">
                  <tr>
                    <th className="px-4 py-3 font-medium">Customer</th>
                    <th className="px-4 py-3 font-medium">Date</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Total</th>
                    <th className="px-4 py-3 font-medium"></th>
                  </tr>
                </thead>
                <tbody>
                  {summary.recent_orders.map((order) => (
                    <tr key={order.id} className="border-b border-line last:border-0">
                      <td className="px-4 py-3 text-ink">{order.customer_name}</td>
                      <td className="px-4 py-3 text-ink-soft">{ORDER_DATE.format(new Date(order.created_at))}</td>
                      <td className="px-4 py-3"><OrderStatusPill status={order.status} /></td>
                      <td className="px-4 py-3 text-ink-soft">{formatInr(order.total)}</td>
                      <td className="px-4 py-3 text-right">
                        <Link href={`/admin/orders/${order.id}`} className="text-xs text-accent underline">
                          View →
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

// A genuinely real "live" number — distinct visitors with a real
// timestamped page-visit event in the last 30 minutes (see
// backend app/modules/analytics), not the fabricated "Users in last 30
// minutes" widget many dashboard templates show with no real session
// tracking behind it. No trend badge: there's no meaningful "previous
// period" for an instantaneous count like this one.
function LiveVisitorsCard({ count }: { count: number }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-4">
      <span className="text-xs font-medium text-ink-soft">Live visitors</span>
      <div className="flex items-baseline gap-2">
        <span className="text-2xl font-semibold text-ink">{count}</span>
        <span className="relative flex h-2 w-2">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-good opacity-75" />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-good" />
        </span>
      </div>
    </div>
  );
}

function StaffDashboard() {
  const [pendingCount, setPendingCount] = useState<number | null>(null);

  useEffect(() => {
    listAdminOrders({ status: "confirmed" })
      .then((orders) => setPendingCount(orders.length))
      .catch(() => setPendingCount(null));
  }, []);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Fulfillment</h1>
      <Link
        href="/admin/orders?status=confirmed"
        className="flex max-w-sm flex-col gap-1 rounded-lg border border-line bg-surface p-4 hover:border-accent"
      >
        <span className="text-xs font-medium text-ink-soft">Confirmed, ready to pack</span>
        <span className="text-2xl font-semibold text-ink">{pendingCount ?? "…"}</span>
      </Link>
      <Link href="/admin/orders" className="self-start text-sm text-accent underline">
        View all orders →
      </Link>
    </div>
  );
}
