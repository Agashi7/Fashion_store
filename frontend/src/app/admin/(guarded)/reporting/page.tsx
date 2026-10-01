"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { BarChart } from "@/components/admin/BarChart";
import { DonutChart } from "@/components/admin/DonutChart";
import { OrderStatusPill } from "@/components/admin/OrderStatusPill";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { flattenCategoryTree, getCategoryTree, listAdminProducts } from "@/lib/api/admin-catalog";
import type { Category, ProductAdmin } from "@/lib/api/admin-catalog";
import { exportReportUrl, getReturnsReport, getSalesReport } from "@/lib/api/admin-reporting";
import type { ReturnsReport, SalesReport } from "@/lib/api/admin-reporting";
import { errorMessage } from "@/lib/api/error-message";
import { compactInr, formatDate, formatInr } from "@/lib/format";

// Design reference: a user-provided screenshot of a "Black Circle"
// admin dashboard — KPI row with real trend badges, a yearly revenue
// bar chart, a category donut with a multi-column legend, and a
// "Recently Orders" table. Honest adaptations, since this is a
// single-storefront reporting page rather than a generic e-commerce
// dashboard:
//   - "+Add Product" dropped — a catalog action, not a reporting one.
//   - The donut's legend uses this store's own real category tree, not
//     the reference's generic apparel categories (Dress/Shoes/Bags/
//     T-shirts) this store doesn't sell.
//   - "Recently Orders" is a real order-level view built by grouping
//     the existing line-item sales report by order_id — the same real
//     rows the detailed CSV/XLSX export already uses, just aggregated
//     to one row per order to match the reference's shape.
//   - The Returns tab (this page's own pre-existing second report,
//     which the reference has no equivalent of) is kept exactly as it
//     was — nothing in the screenshot conflicts with or replaces it.
// Fixed three-letter names: en-IN's own short form is "Sept", which crowds the
// axis on a phone.
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTH_LABEL = (yyyyMm: string) => MONTHS[Number(yyyyMm.slice(5, 7)) - 1] ?? yyyyMm;
const DONUT_PALETTE = ["var(--color-accent)", "var(--color-good)", "var(--color-warn)", "var(--color-danger)", "var(--color-ink-soft)"];
const ORDERS_PAGE_SIZE = 8;

type Tab = "sales" | "returns";

type RecentOrderRow = { orderId: string; date: string; status: string; productSummary: string; priceSum: number };

function groupIntoRecentOrders(report: SalesReport): RecentOrderRow[] {
  const byOrder = new Map<string, { date: string; status: string; products: string[]; priceSum: number }>();
  for (const row of report.rows) {
    const existing = byOrder.get(row.order_id);
    if (existing) {
      existing.products.push(row.product_name);
      existing.priceSum += row.line_total;
    } else {
      byOrder.set(row.order_id, { date: row.order_date, status: row.order_status, products: [row.product_name], priceSum: row.line_total });
    }
  }
  return Array.from(byOrder.entries()).map(([orderId, o]) => ({
    orderId,
    date: o.date,
    status: o.status,
    productSummary: o.products.length > 1 ? `${o.products[0]} +${o.products.length - 1} more` : o.products[0],
    priceSum: o.priceSum,
  }));
}

// Owner-only on the backend (require_owner) — revenue is explicitly
// carved out of the Staff role (Module 13.1), not folded into the
// day-to-day fulfillment work the rest of /admin covers.
export default function ReportingPage() {
  const [tab, setTab] = useState<Tab>("sales");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [productId, setProductId] = useState("");
  const [ordersPage, setOrdersPage] = useState(0);

  const [categories, setCategories] = useState<{ node: Category; depth: number }[]>([]);
  const [products, setProducts] = useState<ProductAdmin[]>([]);

  const [sales, setSales] = useState<SalesReport | null>(null);
  const [returns, setReturns] = useState<ReturnsReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isExporting, setIsExporting] = useState(false);

  useEffect(() => {
    getCategoryTree()
      .then((tree) => setCategories(flattenCategoryTree(tree)))
      .catch(() => {});
    listAdminProducts()
      .then(setProducts)
      .catch(() => {});
  }, []);

  useEffect(() => {
    const filters = { dateFrom: dateFrom || undefined, dateTo: dateTo || undefined, categoryId: categoryId || undefined, productId: productId || undefined };
    if (tab === "sales") {
      getSalesReport(filters)
        .then((report) => {
          setSales(report);
          setError(null);
        })
        .catch((err) => setError(errorMessage(err, "Could not load the sales report — you may not have permission.")));
    } else {
      getReturnsReport(filters)
        .then((report) => {
          setReturns(report);
          setError(null);
        })
        .catch((err) => setError(errorMessage(err, "Could not load the returns report — you may not have permission.")));
    }
  }, [tab, dateFrom, dateTo, categoryId, productId]);

  const recentOrders = useMemo(() => (sales ? groupIntoRecentOrders(sales) : null), [sales]);

  const filterSignature = `${dateFrom}|${dateTo}|${categoryId}|${productId}`;
  const [pagedForSignature, setPagedForSignature] = useState(filterSignature);
  if (pagedForSignature !== filterSignature) {
    setPagedForSignature(filterSignature);
    setOrdersPage(0);
  }

  const ordersTotalPages = recentOrders ? Math.max(1, Math.ceil(recentOrders.length / ORDERS_PAGE_SIZE)) : 1;
  const ordersPageRows = recentOrders?.slice(ordersPage * ORDERS_PAGE_SIZE, (ordersPage + 1) * ORDERS_PAGE_SIZE) ?? [];

  async function handleExport(format: "csv" | "xlsx") {
    setIsExporting(true);
    setError(null);
    try {
      const url = await exportReportUrl(tab, format, { dateFrom: dateFrom || undefined, dateTo: dateTo || undefined, categoryId: categoryId || undefined, productId: productId || undefined });
      window.open(url, "_blank");
    } catch (err) {
      setError(errorMessage(err, "Could not export this report."));
    } finally {
      setIsExporting(false);
    }
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Reports" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="flex gap-1">
        {(["sales", "returns"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setTab(t)}
            className={`rounded-md px-3 py-1.5 text-sm capitalize ${tab === t ? "bg-accent text-accent-ink" : "border border-line text-ink-soft"}`}
          >
            {t}
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-ink-soft">
          From
          <input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm" />
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-soft">
          To
          <input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm" />
        </label>
        {tab === "sales" && (
          <>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Category
              <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
                <option value="">All categories</option>
                {categories.map(({ node, depth }) => (
                  <option key={node.id} value={node.id}>
                    {"—".repeat(depth)} {node.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Product
              <select value={productId} onChange={(e) => setProductId(e.target.value)} className="max-w-[14rem] rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
                <option value="">All products</option>
                {products.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          </>
        )}
        <div className="flex gap-2">
          <button type="button" onClick={() => handleExport("csv")} disabled={isExporting} className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft disabled:opacity-50">
            Export CSV
          </button>
          <button type="button" onClick={() => handleExport("xlsx")} disabled={isExporting} className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft disabled:opacity-50">
            Export XLSX
          </button>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      {tab === "sales" ? (
        sales === null ? (
          <p className="text-sm text-ink-soft">Loading…</p>
        ) : (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <StatCard label="Sales total" value={formatInr(sales.total_revenue)} hint="Product sales, excl. GST" changePercent={sales.revenue_change_percent} />
              <StatCard label="Average order value" value={formatInr(sales.average_order_value)} hint="Product sales, excl. GST" changePercent={sales.average_order_value_change_percent} />
              <StatCard label="Total orders" value={String(sales.total_orders)} changePercent={sales.orders_change_percent} />
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="rounded-lg border border-line bg-surface p-4">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-medium text-ink">Revenue analytics</h2>
                  <span className="text-xs text-ink-soft">Order totals incl. GST · {new Date().getFullYear()}</span>
                </div>
                <BarChart points={sales.monthly_revenue.map((m) => ({ label: MONTH_LABEL(m.month), value: m.revenue }))} formatValue={formatInr} formatAxis={compactInr} />
              </div>

              <div className="rounded-lg border border-line bg-surface p-4">
                <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-medium text-ink">Sales by categories</h2>
                  <span className="text-xs text-ink-soft">Product sales, excl. GST</span>
                </div>
                {sales.revenue_by_category.length === 0 ? (
                  <p className="text-sm text-ink-soft">No sales yet this year.</p>
                ) : (
                  <DonutChart
                    centerLabel="Categories"
                    centerValue={String(sales.revenue_by_category.length)}
                    segments={sales.revenue_by_category.map((c, i) => ({ label: c.category_name, value: c.revenue, color: DONUT_PALETTE[i % DONUT_PALETTE.length] }))}
                    legend={
                      <div className="flex flex-1 flex-col gap-1.5 text-sm">
                        <div className="grid grid-cols-[1fr_auto_auto] gap-x-4 text-xs text-ink-soft">
                          <span>Source</span>
                          <span>Orders</span>
                          <span>Amount</span>
                        </div>
                        {sales.revenue_by_category.map((c, i) => (
                          <div key={c.category_id} className="grid grid-cols-[1fr_auto_auto] items-center gap-x-4">
                            <span className="flex items-center gap-2 text-ink-soft">
                              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: DONUT_PALETTE[i % DONUT_PALETTE.length] }} />
                              {c.category_name}
                            </span>
                            <span className="text-right text-ink-soft">{c.order_count}</span>
                            <span className="text-right font-medium text-ink">{formatInr(c.revenue)}</span>
                          </div>
                        ))}
                      </div>
                    }
                  />
                )}
              </div>
            </div>

            <div className="rounded-lg border border-line bg-surface p-4">
              <h2 className="mb-3 text-sm font-medium text-ink">Recent orders</h2>
              {recentOrders?.length === 0 ? (
                <p className="text-sm text-ink-soft">No sales in this range.</p>
              ) : (
                <>
                  {/* Below sm: a real table doesn't fit a phone screen
                      without horizontal scrolling — a card per order
                      reads better there. sm and up: the table, matching
                      the reference screenshot. Same real data either way. */}
                  <ul className="flex flex-col gap-2 sm:hidden">
                    {ordersPageRows.map((row) => (
                      <li key={row.orderId}>
                        <Link
                          href={`/admin/orders/${row.orderId}`}
                          className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm hover:border-accent"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-xs text-ink-soft">#{row.orderId.slice(0, 8).toUpperCase()}</span>
                            <OrderStatusPill status={row.status} />
                          </div>
                          <span className="text-ink">{row.productSummary}</span>
                          <span className="font-semibold text-ink">{formatInr(row.priceSum)}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>

                  <div className="hidden overflow-x-auto sm:block">
                    <table className="w-full min-w-[640px] text-left text-sm">
                      <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                        <tr>
                          <th className="px-4 py-3 font-medium">Order</th>
                          <th className="px-4 py-3 font-medium">Product</th>
                          <th className="px-4 py-3 font-medium">Amount</th>
                          <th className="px-4 py-3 font-medium">Status</th>
                          <th className="px-4 py-3 font-medium"><span className="sr-only">Actions</span></th>
                        </tr>
                      </thead>
                      <tbody>
                        {ordersPageRows.map((row) => (
                          <tr key={row.orderId} className="border-b border-line last:border-0">
                            <td className="px-4 py-3 font-mono text-xs text-ink-soft">#{row.orderId.slice(0, 8).toUpperCase()}</td>
                            <td className="px-4 py-3 text-ink">{row.productSummary}</td>
                            <td className="px-4 py-3 text-ink">{formatInr(row.priceSum)}</td>
                            <td className="px-4 py-3">
                              <OrderStatusPill status={row.status} />
                            </td>
                            <td className="px-4 py-3">
                              <Link href={`/admin/orders/${row.orderId}`} className="text-accent underline">
                                View →
                              </Link>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination page={ordersPage} totalPages={ordersTotalPages} onChange={setOrdersPage} totalItems={recentOrders?.length ?? 0} pageSize={ORDERS_PAGE_SIZE} />
                </>
              )}
            </div>
          </>
        )
      ) : (
        <ReturnsReportView report={returns} />
      )}
    </div>
  );
}

function ReturnsReportView({ report }: { report: ReturnsReport | null }) {
  if (!report) return <p className="text-sm text-ink-soft">Loading…</p>;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-6 rounded-lg border border-line bg-surface p-4 text-sm">
        <div>
          <div className="text-xs text-ink-soft">Requests</div>
          <div className="text-lg font-semibold text-ink">{report.total_requests}</div>
        </div>
        <div>
          <div className="text-xs text-ink-soft">Refunded</div>
          <div className="text-lg font-semibold text-ink">{formatInr(report.total_refunded_amount)}</div>
        </div>
        {Object.entries(report.requests_by_reason).map(([reason, count]) => (
          <div key={reason}>
            <div className="text-xs text-ink-soft capitalize">{reason.replace(/_/g, " ")}</div>
            <div className="text-lg font-semibold text-ink">{count}</div>
          </div>
        ))}
      </div>

      {report.rows.length === 0 ? (
        <p className="text-sm text-ink-soft">No returns in this range.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-line">
          <table className="w-full text-left text-sm">
            <thead className="bg-surface text-xs text-ink-soft">
              <tr>
                <th className="px-3 py-2">Requested</th>
                <th className="px-3 py-2">Product</th>
                <th className="px-3 py-2">Reason</th>
                <th className="px-3 py-2">Status</th>
                <th className="px-3 py-2">Refund</th>
              </tr>
            </thead>
            <tbody>
              {report.rows.map((row) => (
                <tr key={row.return_id} className="border-t border-line">
                  <td className="px-3 py-2 text-ink-soft">{formatDate(row.requested_at)}</td>
                  <td className="px-3 py-2 text-ink">
                    {row.product_name} <span className="text-ink-soft">({row.size} / {row.color})</span>
                  </td>
                  <td className="px-3 py-2 text-ink-soft capitalize">{row.reason.replace(/_/g, " ")}</td>
                  <td className="px-3 py-2 text-ink-soft capitalize">{row.status}</td>
                  <td className="px-3 py-2 text-ink">{row.refund_amount != null ? formatInr(row.refund_amount) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
