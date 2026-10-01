import Link from "next/link";
import type { Order } from "@/lib/api/orders";
import { serverGet } from "@/lib/api/server";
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

// Server-rendered (F78): the list arrives in the HTML, no empty shell and no
// fetch-after-hydration waterfall. Nothing here is interactive.
export default async function OrdersPage() {
  const orders = await serverGet<Order[]>("customer", "/orders", { returnTo: "/account/orders" });

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="font-serif text-xl font-semibold text-ink">Your orders</h1>
      {orders.length === 0 && <p className="text-sm text-ink-soft">No orders yet.</p>}
      <ul className="flex flex-col gap-3">
        {orders.map((order) => (
          <li key={order.id}>
            <Link
              href={`/account/orders/${order.id}`}
              className="flex items-center justify-between rounded-lg border border-line bg-surface p-4 text-sm hover:border-accent"
            >
              <div className="flex flex-col gap-0.5">
                <span className="font-mono text-ink">{order.id.slice(0, 8)}</span>
                <span className="text-xs text-ink-soft">{new Date(order.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" })}</span>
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
