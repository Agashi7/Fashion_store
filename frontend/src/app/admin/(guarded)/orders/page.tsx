"use client";

import Link from "next/link";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { OrderStatusPill, ORDER_STATUS_LABEL } from "@/components/admin/OrderStatusPill";
import { StatCard } from "@/components/admin/StatCard";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order, OrderStatus, PaymentType } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

const STATUS_OPTIONS: OrderStatus[] = [
  "placed",
  "confirmed",
  "packed",
  "shipped",
  "out_for_delivery",
  "delivered",
  "cancelled",
  "returned",
];
const PAYMENT_OPTIONS: PaymentType[] = ["cod", "prepaid_full", "cod_token_advance"];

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

  const [status, setStatus] = useState<OrderStatus | "">((searchParams.get("status") as OrderStatus) || "");
  const [paymentType, setPaymentType] = useState<PaymentType | "">("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [pincode, setPincode] = useState("");

  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  // A separate, always-unfiltered fetch for the KPI row above — so
  // "Total orders" etc. reflect the whole queue regardless of whatever
  // status/date/pincode filter is currently narrowing the table below,
  // same "overview stays independent of the filter" idea as the
  // Customers page's own overview panel. There's no dedicated backend
  // stats endpoint (GET /orders/admin is the only admin read route), so
  // these are real counts derived client-side from the same real data —
  // not a fabricated trend or percentage alongside them.
  const [allOrders, setAllOrders] = useState<Order[] | null>(null);

  useEffect(() => {
    listAdminOrders().then(setAllOrders).catch(() => setAllOrders(null));
  }, []);

  useEffect(() => {
    listAdminOrders({
      status: status || undefined,
      paymentType: paymentType || undefined,
      dateFrom: dateFrom || undefined,
      dateTo: dateTo || undefined,
      pincode: pincode || undefined,
    })
      .then(setOrders)
      .catch((err) => setError(errorMessage(err)));
  }, [status, paymentType, dateFrom, dateTo, pincode]);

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

      <div className="flex flex-wrap gap-3 rounded-lg border border-line bg-surface p-3">
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value as OrderStatus | "")}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        >
          <option value="">All statuses</option>
          {STATUS_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {ORDER_STATUS_LABEL[s]}
            </option>
          ))}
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
          type="date"
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
          aria-label="From date"
        />
        <input
          type="date"
          value={dateTo}
          onChange={(e) => setDateTo(e.target.value)}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
          aria-label="To date"
        />
        <input
          value={pincode}
          onChange={(e) => setPincode(e.target.value.replace(/\D/g, "").slice(0, 6))}
          placeholder="Pincode"
          className="w-28 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {orders === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {orders?.length === 0 && <p className="text-sm text-ink-soft">No orders match these filters.</p>}

      {orders && orders.length > 0 && (
        <>
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per order reads better there.
              sm and up: the table. Same real data, same link, either way. */}
          <ul className="flex flex-col gap-2 sm:hidden">
            {orders.map((order) => (
              <li key={order.id}>
                <Link
                  href={`/admin/orders/${order.id}`}
                  className="flex flex-col gap-1.5 rounded-lg border border-line bg-surface p-4 text-sm hover:border-accent"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-ink">{order.id.slice(0, 8)}</span>
                    <span className="font-semibold text-ink">{formatInr(order.total)}</span>
                  </div>
                  <span className="text-xs text-ink-soft">
                    {order.customer_name} · {order.shipping_address.city} — {order.shipping_address.pincode}
                  </span>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs text-ink-soft">
                      {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                      {" · "}
                      {order.payment_type ?? "—"}
                    </span>
                    <OrderStatusPill status={order.status} />
                  </div>
                </Link>
              </li>
            ))}
          </ul>

          <div className="hidden overflow-x-auto rounded-lg border border-line bg-surface sm:block">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Order ID</th>
                  <th className="px-4 py-3 font-medium">Customer</th>
                  <th className="px-4 py-3 font-medium">Date</th>
                  <th className="px-4 py-3 font-medium">Payment</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Total</th>
                  <th className="px-4 py-3 font-medium"></th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order) => (
                  <tr key={order.id} className="border-b border-line last:border-0">
                    <td className="px-4 py-3 font-mono text-xs text-ink-soft">{order.id.slice(0, 8)}</td>
                    <td className="px-4 py-3">
                      <div className="flex flex-col">
                        <span className="text-ink">{order.customer_name}</span>
                        <span className="text-xs text-ink-soft">
                          {order.shipping_address.city} — {order.shipping_address.pincode}
                        </span>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-ink-soft">
                      {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                    </td>
                    <td className="px-4 py-3 text-ink-soft">{order.payment_type ?? "—"}</td>
                    <td className="px-4 py-3">
                      <OrderStatusPill status={order.status} />
                    </td>
                    <td className="px-4 py-3 font-semibold text-ink">{formatInr(order.total)}</td>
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
  );
}
