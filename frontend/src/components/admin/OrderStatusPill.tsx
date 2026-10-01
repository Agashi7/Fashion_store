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

/** F23 — the real Payment row's status (see Payment.status in
 * app/modules/payments/models.py), not the reference design's flattened
 * "Complete vs Cash On Delivery": a COD order genuinely is unpaid until
 * reconciled, and "authorized"/"partially_refunded" are real states this
 * store's Razorpay integration can actually be in. */
export const PAYMENT_STATUS_LABEL: Record<string, string> = {
  pending: "Pending",
  authorized: "Authorized",
  paid: "Paid",
  failed: "Failed",
  refunded: "Refunded",
  partially_refunded: "Partially refunded",
};

// F23b — the referenced screenshot's Payment Status pills are outlined
// (border + colored text, no fill), not the filled bg-x-soft style used
// everywhere else in this admin shell — matched exactly here since this
// is the one pill directly copying that screenshot's own look.
const PAYMENT_STATUS_STYLE: Record<string, string> = {
  pending: "border border-warn text-warn",
  authorized: "border border-warn text-warn",
  paid: "border border-good text-good",
  failed: "border border-danger text-danger",
  refunded: "border border-danger text-danger",
  partially_refunded: "border border-warn text-warn",
};

export function PaymentStatusPill({
  status,
  paymentType,
}: {
  status: string | null | undefined;
  paymentType?: string | null;
}) {
  if (!status) return <span className="text-xs text-ink-soft">—</span>;
  // A cash-on-delivery order is unpaid until the courier collects — that is
  // the normal state, not a warning. It used to show the same amber "Pending"
  // as a stuck online payment.
  if (status === "pending" && paymentType === "cod") {
    return (
      <span className="inline-flex items-center rounded-full border border-line px-2.5 py-1 text-xs font-medium text-ink-soft">
        Due on delivery
      </span>
    );
  }
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${
        PAYMENT_STATUS_STYLE[status] ?? "border border-line text-ink-soft"
      }`}
    >
      {PAYMENT_STATUS_LABEL[status] ?? status}
    </span>
  );
}
