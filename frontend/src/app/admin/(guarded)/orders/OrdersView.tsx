"use client";

import { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { PaymentStatusPill } from "@/components/admin/OrderStatusPill";
import { Pagination } from "@/components/admin/Pagination";
import { Thumb } from "@/components/admin/Thumb";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order, OrderStatus, PaymentType } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { csvCell } from "@/lib/csv";
import { formatInr } from "@/lib/format";

const PAYMENT_OPTIONS: PaymentType[] = ["cod", "prepaid_full", "cod_token_advance"];
const PAGE_SIZE = 9;

type StatusTab = "all" | "processing" | "shipping" | "completed" | "cancelled";

// The reference screenshot's 4 tabs (All/Shipping/Completed/Cancelled)
// don't have a home for placed/confirmed/packed orders — those haven't
// shipped yet, so folding them into "Shipping" would misreport real
// fulfillment state. Kept the 5th "Processing" tab from the earlier,
// explicit call on this exact question rather than silently reversing
// it under a general "match the screenshot" ask.
const STATUS_TAB_STATUSES: Record<Exclude<StatusTab, "all">, OrderStatus[]> = {
  processing: ["placed", "confirmed", "packed"],
  shipping: ["shipped", "out_for_delivery"],
  completed: ["delivered"],
  cancelled: ["cancelled", "returned"],
};

const STATUS_TABS: { key: StatusTab; label: string }[] = [
  { key: "all", label: "All" },
  { key: "processing", label: "Processing" },
  { key: "shipping", label: "Shipping" },
  { key: "completed", label: "Completed" },
  { key: "cancelled", label: "Cancelled" },
];

function statusTabFor(status: OrderStatus | ""): StatusTab {
  if (!status) return "all";
  for (const [tab, statuses] of Object.entries(STATUS_TAB_STATUSES) as [StatusTab, OrderStatus[]][]) {
    if (statuses.includes(status)) return tab;
  }
  return "all";
}

type SortKey = "newest" | "oldest" | "price_desc" | "price_asc";

// A row per product within an order (the screenshot's own table shape),
// not per order — an order with 3 items shows 3 rows, each carrying that
// order's real id/customer/date alongside its own real product/qty/price.
type OrderLineRow = { order: Order; item: Order["items"][number] };

function monthBounds(month: string): { dateFrom: string; dateTo: string } {
  if (!month) return { dateFrom: "", dateTo: "" };
  const [year, mo] = month.split("-").map(Number);
  const toIso = (d: Date) => d.toISOString().slice(0, 10);
  return { dateFrom: toIso(new Date(year, mo - 1, 1)), dateTo: toIso(new Date(year, mo, 0)) };
}

// useSearchParams() (for the dashboard's `?status=confirmed` deep link)
// needs a Suspense boundary, same as the login pages.
export function OrdersView({ initialOrders }: { initialOrders: Order[] | null }) {
  return (
    <Suspense fallback={null}>
      <OrdersQueue initialOrders={initialOrders} />
    </Suspense>
  );
}

function OrdersQueue({ initialOrders }: { initialOrders: Order[] | null }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [statusTab, setStatusTab] = useState<StatusTab>(statusTabFor((searchParams.get("status") as OrderStatus) || ""));
  const [paymentType, setPaymentType] = useState<PaymentType | "">("");
  const [month, setMonth] = useState(""); // "" = all time, real filter either way
  const [pincode, setPincode] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortKey>("newest");
  const [page, setPage] = useState(0);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  const [orders, setOrders] = useState<Order[] | null>(initialOrders);
  // The server already supplied the unfiltered list: skip exactly the first fetch.
  const skipFirstFetch = useRef(initialOrders !== null);
  const [error, setError] = useState<string | null>(null);

  const { dateFrom, dateTo } = monthBounds(month);

  // Status is deliberately not sent to the backend here — a tab covers
  // several real statuses at once (e.g. "Processing" = placed+confirmed+
  // packed), which the single-status backend filter can't express in one
  // call. Applied client-side below instead, over this same real,
  // already-fetched set.
  useEffect(() => {
    if (skipFirstFetch.current) {
      skipFirstFetch.current = false;
      return;
    }
    listAdminOrders({
      paymentType: paymentType || undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      pincode: pincode || undefined,
    })
      .then(setOrders)
      .catch((err) => setError(errorMessage(err)));
  }, [paymentType, dateFrom, dateTo, pincode]);

  const rows = useMemo(() => {
    if (!orders) return null;
    const statusFiltered = statusTab === "all" ? orders : orders.filter((o) => STATUS_TAB_STATUSES[statusTab].includes(o.status));
    const flattened: OrderLineRow[] = statusFiltered.flatMap((order) => order.items.map((item) => ({ order, item })));

    const q = search.trim().toLowerCase();
    const searched = q
      ? flattened.filter(
          ({ order, item }) =>
            order.id.toLowerCase().includes(q) ||
            order.customer_name.toLowerCase().includes(q) ||
            item.product_name.toLowerCase().includes(q),
        )
      : flattened;

    const sorted = [...searched].sort((a, b) => {
      switch (sort) {
        case "oldest":
          return new Date(a.order.created_at).getTime() - new Date(b.order.created_at).getTime();
        case "price_desc":
          return b.item.line_total - a.item.line_total;
        case "price_asc":
          return a.item.line_total - b.item.line_total;
        case "newest":
        default:
          return new Date(b.order.created_at).getTime() - new Date(a.order.created_at).getTime();
      }
    });
    return sorted;
  }, [orders, statusTab, search, sort]);

  // A new filter/search/sort invalidates the current page — adjusted
  // here, at render time (same pattern as the Customers page's own
  // search-reset), rather than in its own effect.
  const pageSignature = `${statusTab}|${paymentType}|${month}|${pincode}|${search}|${sort}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];
  const pageRowIds = pageRows.map((r) => r.item.id);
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

  // Exports whatever's checked, or — with nothing checked — every row
  // currently matching the filters/search/sort above (not just this
  // page). Real data either way, never a placeholder file.
  function handleExport() {
    if (!rows || rows.length === 0) return;
    const exportRows = selectedIds.size > 0 ? rows.filter((r) => selectedIds.has(r.item.id)) : rows;
    const header = ["Order ID", "Customer", "Date", "Product", "Size", "Color", "Qty", "Price", "Payment Status", "Order Status"];
    const csvRows = exportRows.map(({ order, item }) => [
      order.id,
      order.customer_name,
      new Date(order.created_at).toISOString().slice(0, 10),
      item.product_name,
      item.size,
      item.color,
      String(item.quantity),
      item.price_at_purchase.toFixed(2),
      order.payment_status ?? "",
      order.status,
    ]);
    const csv = [header, ...csvRows].map((r) => r.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `orders-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Orders" for
    // this route (lib/admin/nav.ts's getPageTitle); the reference
    // screenshot's title sits in that same header position, just in a
    // template with no equivalent shared topbar of its own.
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-end gap-2">
        <div className="flex items-center gap-1">
          <input
            type="month"
            value={month}
            onChange={(e) => setMonth(e.target.value)}
            className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
            aria-label="Filter by month"
          />
          {month && (
            <button type="button" onClick={() => setMonth("")} className="text-xs text-ink-soft hover:text-ink" aria-label="Clear month filter">
              ✕
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={handleExport}
          disabled={!rows || rows.length === 0}
          className="flex items-center gap-1.5 rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent disabled:opacity-40"
        >
          <DownloadIcon />
          {selectedIds.size > 0 ? `Export (${selectedIds.size})` : "Export"}
        </button>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 rounded-md border border-line bg-surface p-1">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setStatusTab(tab.key)}
              className={`rounded px-3 py-1.5 text-xs font-medium ${
                statusTab === tab.key ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by ID, Name…"
            className="w-56 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
          />
          <select
            value={sort}
            onChange={(e) => setSort(e.target.value as SortKey)}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
            aria-label="Sort by"
          >
            <option value="newest">Sort by: Newest</option>
            <option value="oldest">Sort by: Oldest</option>
            <option value="price_desc">Sort by: Price high–low</option>
            <option value="price_asc">Sort by: Price low–high</option>
          </select>
          <details className="relative">
            <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-md border border-line bg-surface px-3 py-1.5 text-sm text-ink hover:border-accent [&::-webkit-details-marker]:hidden">
              <FilterIcon /> Filter
            </summary>
            <div className="absolute right-0 z-20 mt-2 w-64 rounded-lg border border-line bg-surface p-3 shadow-lg">
              <label className="mb-1 block text-xs font-medium text-ink-soft">Payment type</label>
              <select
                value={paymentType}
                onChange={(e) => setPaymentType(e.target.value as PaymentType | "")}
                className="mb-3 w-full rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
              >
                <option value="">All payment types</option>
                {PAYMENT_OPTIONS.map((p) => (
                  <option key={p} value={p}>
                    {p}
                  </option>
                ))}
              </select>
              <label className="mb-1 block text-xs font-medium text-ink-soft">Pincode</label>
              <input
                value={pincode}
                onChange={(e) => setPincode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                placeholder="e.g. 628501"
                className="w-full rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
              />
            </div>
          </details>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No orders match these filters.</p>}

      {rows && rows.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per line item reads better
              there (no select checkboxes on this smaller view). sm and
              up: the table, matching the reference screenshot. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {pageRows.map(({ order, item }) => (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => router.push(`/admin/orders/${order.id}`)}
                  className="flex w-full flex-col gap-1.5 rounded-lg border border-line p-3 text-left text-sm hover:border-accent"
                >
                  <div className="flex items-center gap-2">
                    <Thumb url={item.product_image_url} alt={item.product_name} />
                    <div className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-ink">{item.product_name}</span>
                      <span className="text-xs text-ink-soft">Qty {item.quantity}</span>
                    </div>
                    <span className="font-semibold text-ink">{formatInr(item.line_total)}</span>
                  </div>
                  <span className="font-mono text-xs text-ink-soft">
                    {order.id.slice(0, 8)} · {order.customer_name}
                  </span>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-ink-soft">
                      {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" })}
                    </span>
                    <PaymentStatusPill status={order.payment_status} />
                  </div>
                </button>
              </li>
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <input type="checkbox" aria-label="Select all order lines on this page" checked={allOnPageSelected} onChange={toggleAllOnPage} className="h-4 w-4 rounded border-line" />
                  </th>
                  <th className="px-4 py-3 font-medium">Product Name</th>
                  <th className="px-4 py-3 font-medium">Order ID</th>
                  <th className="px-4 py-3 font-medium">Customer Name</th>
                  <th className="px-4 py-3 font-medium">Date</th>
                  <th className="px-4 py-3 font-medium">QTY</th>
                  <th className="px-4 py-3 font-medium">Price</th>
                  <th className="px-4 py-3 font-medium">Payment Status</th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map(({ order, item }) => (
                  <tr
                    key={item.id}
                    onClick={() => router.push(`/admin/orders/${order.id}`)}
                    className={`cursor-pointer border-b border-line last:border-0 hover:bg-bg ${selectedIds.has(item.id) ? "bg-accent/5" : ""}`}
                  >
                    <td className="px-4 py-3" onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={`Select ${item.product_name} on order ${order.id.slice(0, 8)}`}
                        checked={selectedIds.has(item.id)}
                        onChange={() => toggleRow(item.id)}
                        className="h-4 w-4 rounded border-line"
                      />
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <Thumb url={item.product_image_url} alt={item.product_name} />
                        <div className="flex flex-col">
                          <span className="text-ink">{item.product_name}</span>
                          <span className="text-[11px] text-ink-soft">
                            {item.size} / {item.color}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-soft">#{order.id.slice(0, 8).toUpperCase()}</td>
                    <td className="px-4 py-3 text-ink">{order.customer_name}</td>
                    <td className="px-4 py-3 text-ink-soft">
                      {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" })}
                    </td>
                    <td className="px-4 py-3 text-ink-soft">{item.quantity}</td>
                    <td className="px-4 py-3 font-semibold text-ink">{formatInr(item.line_total)}</td>
                    <td className="px-4 py-3">
                      <PaymentStatusPill status={order.payment_status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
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
