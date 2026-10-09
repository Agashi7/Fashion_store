"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import type { Staff, StaffWorkload } from "@/lib/api/staff";
import { StaffDashboard } from "./StaffDashboard";
import { useStaffStore } from "@/store/staff-store";
import { DashboardError, DashboardSkeleton } from "@/components/admin/DashboardStates";
import { OrderPipeline } from "@/components/admin/OrderPipeline";
import { OrderStatusPill } from "@/components/admin/OrderStatusPill";
import { TrendBadge } from "@/components/admin/StatCard";
import { WeeklyLineChart } from "@/components/admin/WeeklyLineChart";
import { getDashboardSummary } from "@/lib/api/dashboard";
import type { DashboardSummary } from "@/lib/api/dashboard";
import { errorMessage } from "@/lib/api/error-message";
import { compactInr, formatDateTime, formatInr } from "@/lib/format";
import { CustomerName } from "@/components/admin/CustomerName";

// Pinned timezones: these components render on the server too, and a viewer-
// local format would differ between server and browser (hydration mismatch).
const DAY_LABEL = new Intl.DateTimeFormat("en-IN", { weekday: "short", timeZone: "UTC" });

// /reporting is require_owner, not require_any_staff (Module 13.1 carves
// financial reports out of the Staff role explicitly) — so this renders
// two different dashboards rather than one that 403s for half its
// audience: the owner gets the real summary, staff get their workload
// (StaffDashboard) — counts and stock, never revenue.
export function DashboardView({
  initialStaff,
  initialSummary,
  initialWorkload,
}: {
  initialStaff: Staff | null;
  initialSummary: DashboardSummary | null;
  initialWorkload: StaffWorkload | null;
}) {
  const storeStaff = useStaffStore((state) => state.staff);
  const staff = storeStaff ?? initialStaff;

  if (!staff) return <DashboardSkeleton variant="owner" />;

  return staff.role === "owner" ? (
    <OwnerDashboard staff={staff} initialSummary={initialSummary} />
  ) : (
    <StaffDashboard staff={staff} initialWorkload={initialWorkload} />
  );
}

type ChartMetric = "revenue" | "orders" | "new_customers";

const CHART_TABS: { key: ChartMetric; label: string }[] = [
  { key: "revenue", label: "Revenue" },
  { key: "orders", label: "Orders" },
  { key: "new_customers", label: "New customers" },
];

const CARD = "rounded-lg border border-line bg-surface p-5";

function OwnerDashboard({ staff, initialSummary }: { staff: Staff; initialSummary: DashboardSummary | null }) {
  const [summary, setSummary] = useState<DashboardSummary | null>(initialSummary);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [chartMetric, setChartMetric] = useState<ChartMetric>("revenue");

  useEffect(() => {
    if (initialSummary !== null && attempt === 0) return; // server-rendered: already here
    let cancelled = false;
    getDashboardSummary()
      .then((next) => {
        if (!cancelled) setSummary(next);
      })
      .catch((err) => {
        if (!cancelled) setError(errorMessage(err));
      });
    return () => {
      cancelled = true;
    };
  }, [initialSummary, attempt]);

  const chartPoints = useMemo(
    () =>
      summary?.daily.map((d) => ({
        label: DAY_LABEL.format(new Date(`${d.date}T00:00:00Z`)),
        value: chartMetric === "revenue" ? Math.round(d.revenue) : d[chartMetric],
      })) ?? [],
    [summary, chartMetric],
  );

  if (error) {
    return (
      <DashboardError
        message={error}
        onRetry={() => {
          setError(null);
          setSummary(null);
          setAttempt((n) => n + 1);
        }}
      />
    );
  }
  if (!summary) return <DashboardSkeleton variant="owner" />;

  const maxStateRevenue = Math.max(1, ...summary.sales_by_state.map((s) => s.revenue));
  const maxTopUnits = Math.max(1, ...summary.top_selling_products.map((p) => p.units_sold));
  const toPack = summary.pending_to_pack_count;
  const firstName = staff.name?.split(" ")[0];

  // The headline figure follows the chart tab. Revenue and orders have a real
  // previous period to compare against; new customers does not, so it shows
  // no badge rather than an invented one.
  const newCustomersPeriod = summary.daily.reduce((sum, d) => sum + d.new_customers, 0);
  const headline =
    chartMetric === "revenue"
      ? { title: "Revenue (7 days)", value: formatInr(summary.revenue_period), change: summary.revenue_change_percent, hint: "Order totals, incl. GST" }
      : chartMetric === "orders"
        ? { title: "Orders (7 days)", value: String(summary.orders_period), change: summary.orders_change_percent, hint: "Orders that count as a sale" }
        : { title: "New customers (7 days)", value: String(newCustomersPeriod), change: null, hint: "Registered, not guest checkouts" };

  return (
    // No page-level <h1> here — the admin topbar (F20b's AdminTopBar,
    // driven by lib/admin/nav.ts's getPageTitle) already shows "Dashboard"
    // for this route; a second one directly below it just repeated the
    // same word.
    <div className="flex flex-col gap-6">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h2 className="font-serif text-3xl font-semibold text-ink">{firstName ? `Welcome back, ${firstName}` : "Welcome back"}</h2>
          <p className="text-sm text-ink-soft" data-testid="owner-summary">
            {toPack === 0
              ? "Nothing is waiting to be packed right now."
              : `${toPack} ${toPack === 1 ? "order is" : "orders are"} waiting to be packed.`}
          </p>
        </div>
        {toPack > 0 && (
          <Link
            href="/admin/orders?status=confirmed"
            className="inline-flex min-h-11 items-center rounded-lg bg-accent px-5 text-sm font-semibold text-accent-ink transition-transform active:scale-[0.97]"
          >
            Pack {toPack} {toPack === 1 ? "order" : "orders"}
          </Link>
        )}
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <section className={`${CARD} lg:col-span-8`} aria-labelledby="headline-title">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 id="headline-title" className="text-sm font-medium text-ink-soft">
                {headline.title}
              </h2>
              <div className="mt-1 flex flex-wrap items-baseline gap-3">
                <span className="text-4xl font-semibold leading-tight tracking-tight text-ink tabular-nums">{headline.value}</span>
                {headline.change != null && <TrendBadge percent={headline.change} />}
              </div>
              <p className="text-[13px] text-ink-soft">
                {headline.hint}
                {headline.change != null && " · compared with the 7 days before"}
              </p>
            </div>
            <div className="flex gap-1 rounded-lg border border-line p-0.5" role="group" aria-label="Chart metric">
              {CHART_TABS.map((tab) => (
                <button
                  key={tab.key}
                  type="button"
                  aria-pressed={chartMetric === tab.key}
                  onClick={() => setChartMetric(tab.key)}
                  className={`min-h-9 rounded-md px-3 text-sm font-medium transition-colors ${
                    chartMetric === tab.key ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-4">
            <WeeklyLineChart
              points={chartPoints}
              formatValue={chartMetric === "revenue" ? formatInr : undefined}
              formatAxis={chartMetric === "revenue" ? compactInr : undefined}
            />
          </div>

          <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-[13px] text-ink-soft">
            <p>
              Cancelled in these 7 days: <span className="font-medium text-ink">{summary.cancelled_orders_period}</span>
              {summary.cancelled_orders_change_percent != null && (
                <>
                  {" "}
                  <TrendBadge percent={summary.cancelled_orders_change_percent} />
                </>
              )}
            </p>
            <details className="group">
              <summary className="inline-flex min-h-11 cursor-pointer items-center font-medium text-accent underline underline-offset-4">
                View as table
              </summary>
              <table className="mt-2 w-full min-w-[260px] text-left text-sm">
                <caption className="sr-only">{headline.title}, by day</caption>
                <thead className="text-ink-soft">
                  <tr>
                    <th scope="col" className="py-1 pr-6 font-medium">Day</th>
                    <th scope="col" className="py-1 font-medium">{CHART_TABS.find((t) => t.key === chartMetric)?.label}</th>
                  </tr>
                </thead>
                <tbody>
                  {chartPoints.map((p, i) => (
                    <tr key={`${p.label}-${i}`} className="border-t border-line">
                      <td className="py-1 pr-6 text-ink">{p.label}</td>
                      <td className="py-1 text-ink tabular-nums">{chartMetric === "revenue" ? formatInr(p.value) : p.value}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </details>
          </div>
        </section>

        <section className={`${CARD} lg:col-span-4`} aria-labelledby="today-title">
          <h2 id="today-title" className="text-sm font-semibold text-ink">Today</h2>
          <dl className="mt-2 flex flex-col">
            <div className="flex items-baseline justify-between gap-3 border-b border-line py-3.5">
              <dt className="text-sm text-ink-soft">Orders</dt>
              <dd className="text-2xl font-semibold tracking-tight text-ink tabular-nums">{summary.today_orders_count}</dd>
            </div>
            <div className="flex items-baseline justify-between gap-3 border-b border-line py-3.5">
              <dt className="text-sm text-ink-soft">
                Revenue
                <span className="block text-[13px]">Order totals, incl. GST</span>
              </dt>
              <dd className="text-2xl font-semibold tracking-tight text-ink tabular-nums">{formatInr(summary.today_revenue)}</dd>
            </div>
            {/* A genuinely real "live" number — distinct visitors with a real
                timestamped page-visit event in the last 30 minutes (see
                backend app/modules/analytics), not a fabricated widget. */}
            <div className="flex items-baseline justify-between gap-3 py-3.5">
              <dt className="text-sm text-ink-soft">
                Visitors now
                <span className="block text-[13px]">Active in the last 30 minutes</span>
              </dt>
              <dd className="text-2xl font-semibold tracking-tight text-ink tabular-nums">{summary.active_visitors_last_30_min}</dd>
            </div>
          </dl>
        </section>
      </div>

      <section className={CARD} aria-labelledby="pipeline-title">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <h2 id="pipeline-title" className="text-sm font-semibold text-ink">Order pipeline</h2>
          <p className="text-[13px] text-ink-soft">Where orders are now. Delivered counts the last 7 days.</p>
        </div>
        <div className="mt-6">
          <OrderPipeline
            layout="responsive"
            label="Order pipeline"
            stages={[
              { key: "confirmed", label: "Confirmed", hint: "Waiting to be packed", count: summary.pending_to_pack_count, active: true, href: "/admin/orders?status=confirmed", action: "Pack these" },
              { key: "packed", label: "Packed", hint: "Ready for the courier", count: summary.packed_count, active: true, href: "/admin/orders?status=packed", action: "Hand over" },
              { key: "transit", label: "In transit", hint: "With the courier", count: summary.in_transit_count, href: "/admin/orders?status=shipped", action: "Track these" },
              { key: "delivered", label: "Delivered", hint: "In the last 7 days", count: summary.delivered_period_count },
            ]}
          />
        </div>
      </section>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        {/* The reference dashboard's "Sales by Country" — adapted honestly:
            this store only ships within India, so a real delivery-state
            breakdown is the equivalent that's actually true here. */}
        <section className={`${CARD} lg:col-span-5`} aria-labelledby="states-title">
          <h2 id="states-title" className="text-sm font-semibold text-ink">Sales by state</h2>
          <p className="text-[13px] text-ink-soft">Last 7 days · order totals, incl. GST</p>
          {summary.sales_by_state.length === 0 ? (
            <p className="mt-4 text-sm text-ink-soft">No orders in the last 7 days. Sales will appear here once orders arrive.</p>
          ) : (
            <ul className="mt-4 flex flex-col gap-3.5 text-sm">
              {summary.sales_by_state.map((row) => (
                <li key={row.state}>
                  <div className="flex justify-between gap-3">
                    <span className="text-ink">{row.state}</span>
                    <span className="font-medium text-ink tabular-nums">{formatInr(row.revenue)}</span>
                  </div>
                  <div className="mt-1.5 h-2 rounded bg-bg">
                    <div className="h-2 rounded bg-accent" style={{ width: `${Math.max(4, (row.revenue / maxStateRevenue) * 100)}%` }} />
                  </div>
                  <span className="text-[13px] text-ink-soft">{row.order_count} {row.order_count === 1 ? "order" : "orders"}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className={`${CARD} lg:col-span-4`} aria-labelledby="top-title">
          <h2 id="top-title" className="text-sm font-semibold text-ink">Top selling</h2>
          <p className="text-[13px] text-ink-soft">All time · product sales, excl. GST</p>
          {summary.top_selling_products.length === 0 ? (
            <p className="mt-4 text-sm text-ink-soft">No sales yet. Your best sellers will rank here.</p>
          ) : (
            <ol className="mt-4 flex flex-col gap-3.5 text-sm">
              {summary.top_selling_products.map((p, i) => (
                <li key={p.product_id}>
                  <div className="flex justify-between gap-3">
                    <span className="min-w-0 truncate text-ink" title={p.product_name}>
                      <span className="mr-2 text-ink-soft tabular-nums">{i + 1}</span>
                      {p.product_name}
                    </span>
                    <span className="shrink-0 font-medium text-ink tabular-nums">{formatInr(p.revenue)}</span>
                  </div>
                  <div className="mt-1.5 h-2 rounded bg-bg">
                    <div className="h-2 rounded bg-accent" style={{ width: `${Math.max(4, (p.units_sold / maxTopUnits) * 100)}%` }} />
                  </div>
                  <span className="text-[13px] text-ink-soft">{p.units_sold} sold</span>
                </li>
              ))}
            </ol>
          )}
        </section>

        <section className={`${CARD} lg:col-span-3`} aria-labelledby="low-title">
          <h2 id="low-title" className="text-sm font-semibold text-ink">Low stock</h2>
          <p className="text-[13px] text-ink-soft">Restock these first</p>
          {summary.low_stock_variants.length === 0 ? (
            <p className="mt-4 text-sm text-ink-soft">Nothing is low on stock.</p>
          ) : (
            <ul className="mt-2 flex flex-col text-sm">
              {summary.low_stock_variants.map((v) => (
                <li key={v.variant_id} className="flex items-center justify-between gap-3 border-b border-line py-3 last:border-0">
                  <span className="min-w-0">
                    <span className="block truncate text-ink" title={v.product_name}>{v.product_name}</span>
                    <span className="block text-[13px] text-ink-soft">{v.size} / {v.color}</span>
                  </span>
                  <span className={`shrink-0 font-semibold tabular-nums ${v.stock_qty <= 1 ? "text-danger" : "text-warn"}`}>{v.stock_qty} left</span>
                </li>
              ))}
            </ul>
          )}
          <Link href="/admin/catalog" className="mt-2 inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink">
            Open catalog
          </Link>
        </section>
      </div>

      <section className="rounded-lg border border-line bg-surface" aria-labelledby="recent-title">
        <div className="flex items-baseline justify-between gap-3 px-5 pt-5">
          <h2 id="recent-title" className="text-sm font-semibold text-ink">Recent orders</h2>
          <Link href="/admin/orders" className="inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink">
            View all orders
          </Link>
        </div>
        {summary.recent_orders.length === 0 ? (
          <p className="px-5 pb-5 text-sm text-ink-soft">No orders yet. New orders will show up here as they come in.</p>
        ) : (
          <>
            {/* Below sm: a real table just doesn't fit a phone screen without
                horizontal scrolling — a card per order reads better there.
                sm and up: the table. Same real data either way. */}
            <ul className="flex flex-col gap-2 p-3 sm:hidden">
              {summary.recent_orders.map((order) => (
                <li key={order.id}>
                  <Link
                    href={`/admin/orders/${order.id}`}
                    className="flex flex-col gap-1 rounded-lg border border-line p-3 text-sm hover:border-accent"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <CustomerName name={order.customer_name} className="font-medium text-ink" />
                      <span className="font-semibold text-ink tabular-nums">{formatInr(order.total)}</span>
                    </div>
                    <div className="flex items-center justify-between gap-2 text-[13px] text-ink-soft">
                      <span>{formatDateTime(order.created_at)}</span>
                      <OrderStatusPill status={order.status} />
                    </div>
                  </Link>
                </li>
              ))}
            </ul>

            <div className="mt-3 hidden overflow-x-auto sm:block">
              <table className="w-full min-w-[560px] text-left text-sm">
                <thead className="border-y border-line bg-bg text-[13px] text-ink-soft">
                  <tr>
                    <th scope="col" className="px-5 py-2.5 font-medium">Customer</th>
                    <th scope="col" className="px-5 py-2.5 font-medium">Placed</th>
                    <th scope="col" className="px-5 py-2.5 font-medium">Status</th>
                    <th scope="col" className="px-5 py-2.5 text-right font-medium">Total</th>
                    <th scope="col" className="px-5 py-2.5"><span className="sr-only">Action</span></th>
                  </tr>
                </thead>
                <tbody>
                  {summary.recent_orders.map((order) => (
                    <tr key={order.id} className="border-b border-line last:border-0 hover:bg-bg">
                      <td className="px-5 py-3"><CustomerName name={order.customer_name} /></td>
                      <td className="px-5 py-3 text-ink-soft">{formatDateTime(order.created_at)}</td>
                      <td className="px-5 py-3"><OrderStatusPill status={order.status} /></td>
                      <td className="px-5 py-3 text-right font-semibold text-ink tabular-nums">{formatInr(order.total)}</td>
                      <td className="px-5 py-3 text-right">
                        <Link
                          href={`/admin/orders/${order.id}`}
                          className="inline-flex min-h-9 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink"
                        >
                          View<span className="sr-only"> order from {order.customer_name}</span>
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>
    </div>
  );
}
