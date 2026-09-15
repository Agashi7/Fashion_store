"use client";

import { useEffect, useState } from "react";
import { flattenCategoryTree, getCategoryTree, listAdminProducts } from "@/lib/api/admin-catalog";
import type { Category } from "@/lib/api/admin-catalog";
import type { ProductAdmin } from "@/lib/api/admin-catalog";
import { exportReportUrl, getReturnsReport, getSalesReport } from "@/lib/api/admin-reporting";
import type { ReturnsReport, SalesReport } from "@/lib/api/admin-reporting";
import { errorMessage } from "@/lib/api/error-message";

const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
const DATE = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

type Tab = "sales" | "returns";

// Owner-only on the backend (require_owner) — revenue is explicitly
// carved out of the Staff role (Module 13.1), not folded into the
// day-to-day fulfillment work the rest of /admin covers.
export default function ReportingPage() {
  const [tab, setTab] = useState<Tab>("sales");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [categoryId, setCategoryId] = useState("");
  const [productId, setProductId] = useState("");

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

      {tab === "sales" ? <SalesReportView report={sales} /> : <ReturnsReportView report={returns} />}
    </div>
  );
}

function SalesReportView({ report }: { report: SalesReport | null }) {
  if (!report) return <p className="text-sm text-ink-soft">Loading…</p>;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-6 rounded-lg border border-line bg-surface p-4 text-sm">
        <div>
          <div className="text-xs text-ink-soft">Units sold</div>
          <div className="text-lg font-semibold text-ink">{report.total_quantity}</div>
        </div>
        <div>
          <div className="text-xs text-ink-soft">Revenue</div>
          <div className="text-lg font-semibold text-ink">{INR.format(report.total_revenue)}</div>
        </div>
      </div>

      {report.rows.length === 0 ? (
        <p className="text-sm text-ink-soft">No sales in this range.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-line">
          <table className="w-full text-left text-sm">
            <thead className="bg-surface text-xs text-ink-soft">
              <tr>
                <th className="px-3 py-2">Date</th>
                <th className="px-3 py-2">Product</th>
                <th className="px-3 py-2">Category</th>
                <th className="px-3 py-2">Variant</th>
                <th className="px-3 py-2">Qty</th>
                <th className="px-3 py-2">Line total</th>
                <th className="px-3 py-2">Order status</th>
              </tr>
            </thead>
            <tbody>
              {report.rows.map((row, i) => (
                <tr key={`${row.order_id}-${row.product_id}-${row.size}-${row.color}-${i}`} className="border-t border-line">
                  <td className="px-3 py-2 text-ink-soft">{DATE(row.order_date)}</td>
                  <td className="px-3 py-2 text-ink">{row.product_name}</td>
                  <td className="px-3 py-2 text-ink-soft">{row.category_name}</td>
                  <td className="px-3 py-2 text-ink-soft">
                    {row.size} / {row.color}
                  </td>
                  <td className="px-3 py-2 text-ink-soft">{row.quantity}</td>
                  <td className="px-3 py-2 text-ink">{INR.format(row.line_total)}</td>
                  <td className="px-3 py-2 text-ink-soft capitalize">{row.order_status.replace(/_/g, " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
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
          <div className="text-lg font-semibold text-ink">{INR.format(report.total_refunded_amount)}</div>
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
                  <td className="px-3 py-2 text-ink-soft">{DATE(row.requested_at)}</td>
                  <td className="px-3 py-2 text-ink">
                    {row.product_name} <span className="text-ink-soft">({row.size} / {row.color})</span>
                  </td>
                  <td className="px-3 py-2 text-ink-soft capitalize">{row.reason.replace(/_/g, " ")}</td>
                  <td className="px-3 py-2 text-ink-soft capitalize">{row.status}</td>
                  <td className="px-3 py-2 text-ink">{row.refund_amount != null ? INR.format(row.refund_amount) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
