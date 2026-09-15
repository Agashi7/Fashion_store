/** Shared order-status label + colored pill — first built for the
 * Orders page redesign, reused by the Dashboard's Recent Transactions
 * table so the same status reads the same way everywhere it appears.
 * Real progression through the order lifecycle (see backend
 * orders/models.py's OrderStatus), not decoration: neutral until
 * confirmed, accent while actionable, warn while in transit, good once
 * delivered, danger for the two negative outcomes — the same semantic
 * colors every other admin status pill in this app already uses. */
export const ORDER_STATUS_LABEL: Record<string, string> = {
  placed: "Placed",
  confirmed: "Confirmed",
  packed: "Packed",
  shipped: "Shipped",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  cancelled: "Cancelled",
  returned: "Returned",
};

const ORDER_STATUS_STYLE: Record<string, string> = {
  placed: "border border-line text-ink-soft",
  confirmed: "bg-accent/10 text-accent",
  packed: "bg-accent/10 text-accent",
  shipped: "bg-warn-soft text-warn",
  out_for_delivery: "bg-warn-soft text-warn",
  delivered: "bg-good-soft text-good",
  cancelled: "bg-danger/10 text-danger",
  returned: "bg-danger/10 text-danger",
};

export function OrderStatusPill({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${
        ORDER_STATUS_STYLE[status] ?? "border border-line text-ink-soft"
      }`}
    >
      {ORDER_STATUS_LABEL[status] ?? status}
    </span>
  );
}
