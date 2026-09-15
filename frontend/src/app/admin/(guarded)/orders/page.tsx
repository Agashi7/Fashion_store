"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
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

const STATUS_LABEL: Record<string, string> = {
  placed: "Placed",
  confirmed: "Confirmed",
  packed: "Packed",
  shipped: "Shipped",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  cancelled: "Cancelled",
  returned: "Returned",
};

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

  return (
    // No page-level <h1> — the admin topbar already shows "Orders" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">

      <div className="flex flex-wrap gap-3 rounded-lg border border-line bg-surface p-3">
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value as OrderStatus | "")}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        >
          <option value="">All statuses</option>
          {STATUS_OPTIONS.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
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

      <ul className="flex flex-col gap-2">
        {orders?.map((order) => (
          <li key={order.id}>
            <Link
              href={`/admin/orders/${order.id}`}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface p-4 text-sm hover:border-accent"
            >
              <div className="flex flex-col gap-0.5">
                <span className="font-mono text-ink">{order.id.slice(0, 8)}</span>
                <span className="text-xs text-ink-soft">
                  {order.customer_name} · {order.shipping_address.city} — {order.shipping_address.pincode}
                </span>
              </div>
              <span className="text-xs text-ink-soft">
                {new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
              </span>
              <span className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-soft">
                {STATUS_LABEL[order.status] ?? order.status}
              </span>
              <span className="text-xs text-ink-soft">{order.payment_type ?? "—"}</span>
              <span className="font-semibold text-ink">{formatInr(order.total)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
