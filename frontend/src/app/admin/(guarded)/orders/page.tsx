"use client";

import Image from "next/image";
import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { OrderStatusPill, PaymentStatusPill } from "@/components/admin/OrderStatusPill";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order, OrderStatus, PaymentType } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

const PAYMENT_OPTIONS: PaymentType[] = ["cod", "prepaid_full", "cod_token_advance"];
const PAGE_SIZE = 9;

type StatusTab = "all" | "processing" | "shipping" | "completed" | "cancelled";

// The reference design's 4 tabs (All/Shipping/Completed/Cancelled) don't
// have a home for placed/confirmed/packed orders — those haven't shipped
// yet, so folding them into "Shipping" would misreport real fulfillment
// state. A 5th "Processing" tab gives every real OrderStatus a true home.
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

// A row per product within an order (the reference design's own table
// shape), not per order — an order with 3 items shows 3 rows, each
// carrying that order's real id/customer/date/status alongside its own
// real product/qty/price.
type OrderLineRow = { order: Order; item: Order["items"][number] };

function monthBounds(month: string): { dateFrom: string; dateTo: string } {
  if (!month) return { dateFrom: "", dateTo: "" };
  const [year, mo] = month.split("-").map(Number);
  const toIso = (d: Date) => d.toISOString().slice(0, 10);
  return { dateFrom: toIso(new Date(year, mo - 1, 1)), dateTo: toIso(new Date(year, mo, 0)) };
}

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

// useSearchParams() (for the dashboard's `?status=confirmed` deep link)
// needs a Suspense boundary, same as the login pages.
export default function AdminOrdersPage() {
  return (
    <Suspense fallback={null}>
      <OrdersQueue />
    </Suspense>
  );
}

function OrdersQueue() {
  const searchParams = useSearchParams();

  const [statusTab, setStatusTab] = useState<StatusTab>(statusTabFor((searchParams.get("status") as OrderStatus) || ""));
  const [paymentType, setPaymentType] = useState<PaymentType | "">("");
  const [month, setMonth] = useState(""); // "" = all time, real filter either way
  const [pincode, setPincode] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<SortKey>("newest");
  const [page, setPage] = useState(0);

  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  // A separate, always-unfiltered fetch for the KPI row above — so
  // "Total orders" etc. reflect the whole queue regardless of whatever
  // filter is currently narrowing the table below, same "overview stays
  // independent of the filter" idea as the Customers page's own overview
  // panel. There's no dedicated backend stats endpoint (GET /orders/admin
  // is the only admin read route), so these are real counts derived
  // client-side from the same real data — not a fabricated trend.
  const [allOrders, setAllOrders] = useState<Order[] | null>(null);

  useEffect(() => {
    listAdminOrders().then(setAllOrders).catch(() => setAllOrders(null));
  }, []);

  const { dateFrom, dateTo } = monthBounds(month);

  // Status is deliberately not sent to the backend here — a tab covers
  // several real statuses at once (e.g. "Processing" = placed+confirmed+
  // packed), which the single-status backend filter can't express in one
  // call. Applied client-side below instead, over this same real,
  // already-fetched set.
  useEffect(() => {
    listAdminOrders({
      paymentType: paymentType || undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      pincode: pincode || undefined,
    })
      .then(setOrders)
      .catch((err) => setError(errorMessage(err)));
  }, [paymentType, dateFrom, dateTo, pincode]);

  const kpis = useMemo(() => {
    if (!allOrders) return null;
    const count = (statuses: OrderStatus[]) => allOrders.filter((o) => statuses.includes(o.status)).length;
    return {
      total: allOrders.length,
      awaitingFulfillment: count(["placed", "confirmed", "packed"]),
      inTransit: count(["shipped", "out_for_delivery"]),
      delivered: count(["delivered"]),
    };
  }, [allOrders]);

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

  function handleExport() {
    if (!rows || rows.length === 0) return;
    const header = ["Order ID", "Customer", "Date", "Product", "Size", "Color", "Qty", "Price", "Payment Status", "Order Status"];
    const csvRows = rows.map(({ order, item }) => [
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
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard label="Total orders" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Awaiting fulfillment" value={kpis ? String(kpis.awaitingFulfillment) : "…"} href="/admin/orders?status=confirmed" />
        <StatCard label="In transit" value={kpis ? String(kpis.inTransit) : "…"} />
        <StatCard label="Delivered" value={kpis ? String(kpis.delivered) : "…"} />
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
            className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent disabled:opacity-40"
          >
            ↓ Export
          </button>
        </div>
      </div>

      <div className="flex flex-wrap gap-3 rounded-lg border border-line bg-surface p-3">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by order ID, customer, or product…"
          className="min-w-[220px] flex-1 rounded-md border border-line bg-bg px-3 py-1.5 text-sm"
        />
        <select
          value={sort}
          onChange={(e) => setSort(e.target.value as SortKey)}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
          aria-label="Sort by"
        >
          <option value="newest">Newest first</option>
          <option value="oldest">Oldest first</option>
          <option value="price_desc">Price: high to low</option>
          <option value="price_asc">Price: low to high</option>
        </select>
        <select
          value={paymentType}
          onChange={(e) => setPaymentType(e.target.value as PaymentType | "")}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        >
          <option value="">All payment types</option>
          {PAYMENT_OPTIONS.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </select>
        <input
          value={pincode}
          onChange={(e) => setPincode(e.target.value.replace(/\D/g, "").slice(0, 6))}
          placeholder="Pincode"
          className="w-28 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No orders match these filters.</p>}

      {rows && rows.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per line item reads better
              there. sm and up: the table. Same real data either way. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {pageRows.map(({ order, item }) => (
              <li key={item.id}>
                <Link
                  href={`/admin/orders/${order.id}`}
                  className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm hover:border-accent"
                >
                  <div className="flex items-center gap-2">
                    <ItemThumb url={item.product_image_url} name={item.product_name} />
                    <div className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-ink">{item.product_name}</span>
                      <span className="text-xs text-ink-soft">
                        {item.size}/{item.color} · Qty {item.quantity}
                      </span>
                    </div>
                    <span className="font-semibold text-ink">{formatInr(item.line_total)}</span>
                  </div>
                  <span className="font-mono text-xs text-ink-soft">
                    {order.id.slice(0, 8)} · {order.customer_name}
                  </span>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-ink-soft">
                      {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                    </span>
                    <div className="flex items-center gap-1.5">
                      <PaymentStatusPill status={order.payment_status} />
                      <OrderStatusPill status={order.status} />
                    </div>
                  </div>
                </Link>
              </li>
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[980px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Product</th>
                  <th className="px-4 py-3 font-medium">Order ID</th>
                  <th className="px-4 py-3 font-medium">Customer</th>
                  <th className="px-4 py-3 font-medium">Date</th>
                  <th className="px-4 py-3 font-medium">Qty</th>
                  <th className="px-4 py-3 font-medium">Price</th>
                  <th className="px-4 py-3 font-medium">Payment</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium"></th>
                </tr>
              </thead>
              <tbody>
                {pageRows.map(({ order, item }) => (
                  <tr key={item.id} className="border-b border-line last:border-0">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <ItemThumb url={item.product_image_url} name={item.product_name} />
                        <div className="flex flex-col">
                          <span className="text-ink">{item.product_name}</span>
                          <span className="text-xs text-ink-soft">
                            {item.size} / {item.color}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-ink-soft">{order.id.slice(0, 8)}</td>
                    <td className="px-4 py-3 text-ink-soft">{order.customer_name}</td>
                    <td className="px-4 py-3 text-ink-soft">
                      {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                    </td>
                    <td className="px-4 py-3 text-ink-soft">{item.quantity}</td>
                    <td className="px-4 py-3 font-semibold text-ink">{formatInr(item.line_total)}</td>
                    <td className="px-4 py-3">
                      <PaymentStatusPill status={order.payment_status} />
                    </td>
                    <td className="px-4 py-3">
                      <OrderStatusPill status={order.status} />
                    </td>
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

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function ItemThumb({ url, name }: { url: string | null | undefined; name: string }) {
  return (
    <div className="relative h-10 w-10 shrink-0 overflow-hidden rounded-md bg-line">
      {url ? (
        <Image src={url} alt={name} fill sizes="40px" className="object-cover" />
      ) : (
        <div className="flex h-full items-center justify-center text-[10px] text-ink-soft">—</div>
      )}
    </div>
  );
}
