"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listMyOrders } from "@/lib/api/orders";
import type { Order } from "@/lib/api/orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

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

export default function OrdersPage() {
  const [orders, setOrders] = useState<Order[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listMyOrders()
      .then(setOrders)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="font-serif text-xl font-semibold text-ink">Your orders</h1>
      {error && <p className="text-sm text-danger">{error}</p>}
      {orders === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {orders?.length === 0 && <p className="text-sm text-ink-soft">No orders yet.</p>}
      <ul className="flex flex-col gap-3">
        {orders?.map((order) => (
          <li key={order.id}>
            <Link
              href={`/account/orders/${order.id}`}
              className="flex items-center justify-between rounded-lg border border-line bg-surface p-4 text-sm hover:border-accent"
            >
              <div className="flex flex-col gap-0.5">
                <span className="font-mono text-ink">{order.id.slice(0, 8)}</span>
                <span className="text-xs text-ink-soft">{new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
              </div>
              <span className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-soft">
                {STATUS_LABEL[order.status] ?? order.status}
              </span>
              <span className="font-semibold text-ink">{formatInr(order.total)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
