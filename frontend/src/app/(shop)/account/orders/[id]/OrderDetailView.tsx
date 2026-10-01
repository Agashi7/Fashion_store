"use client";

import { useEffect, useState } from "react";
import { cancelOrder, getOrder, requestReturn } from "@/lib/api/orders";
import type { Order, ReturnReason } from "@/lib/api/orders";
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

// Client-side guess at what's still cancellable — the real cutoff is
// server-configured (store_settings.cancellation_cutoff_status) and not
// exposed to the storefront, so this only decides whether to SHOW the
// button; the backend's own rejection is what actually enforces it, and
// its error message is what the shopper sees if this guess is wrong.
const CANCELLABLE_STATUSES = new Set(["placed", "confirmed", "packed"]);

const RETURN_REASONS: { value: ReturnReason; label: string }[] = [
  { value: "size_fit", label: "Size / fit issue" },
  { value: "damaged", label: "Item arrived damaged" },
  { value: "wrong_item", label: "Wrong item received" },
  { value: "quality_issue", label: "Quality issue" },
  { value: "changed_mind", label: "Changed my mind" },
  { value: "other", label: "Other" },
];

export function OrderDetailView({ id, initialOrder }: { id: string; initialOrder: Order | null }) {
  const [order, setOrder] = useState<Order | null>(initialOrder);
  const [error, setError] = useState<string | null>(null);
  const [isCancelling, setIsCancelling] = useState(false);
  const [returnFormFor, setReturnFormFor] = useState<string | null>(null);

  // Direct .then()/.catch() chain rather than a locally-declared async
  // function called from the effect — see the wishlist page for why
  // (react-hooks/set-state-in-effect). handleCancel below sets `order`
  // straight from cancelOrder's response, so there's no separate reload
  // to share with it.
  useEffect(() => {
    if (initialOrder !== null) return; // server-rendered: already here
    getOrder(id)
      .then(setOrder)
      .catch((err) => setError(errorMessage(err, "Could not load this order.")));
  }, [id, initialOrder]);

  async function handleCancel() {
    setIsCancelling(true);
    setError(null);
    try {
      const updated = await cancelOrder(id);
      setOrder(updated);
    } catch (err) {
      setError(errorMessage(err, "Could not cancel this order — it may be too late."));
    } finally {
      setIsCancelling(false);
    }
  }

  if (!order) {
    return <p className="text-sm text-ink-soft">{error ?? "Loading…"}</p>;
  }

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold text-ink">
          Order <span className="font-mono">{order.id.slice(0, 8)}</span>
        </h1>
        <span className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-soft">
          {STATUS_LABEL[order.status] ?? order.status}
        </span>
      </div>

      <ul className="flex flex-col gap-3">
        {order.items.map((item) => (
          <li key={item.id} className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-col gap-0.5">
              <span className="text-ink">{item.product_name}</span>
              <span className="text-xs text-ink-soft">
                {item.size} / {item.color} · Qty {item.quantity}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-semibold text-ink">{formatInr(item.line_total)}</span>
              {order.status === "delivered" && (
                <button
                  type="button"
                  onClick={() => setReturnFormFor(returnFormFor === item.id ? null : item.id)}
                  className="text-xs text-accent underline"
                >
                  Return / Exchange
                </button>
              )}
            </div>
            {returnFormFor === item.id && (
              <ReturnRequestForm
                orderId={order.id}
                orderItemId={item.id}
                onDone={() => setReturnFormFor(null)}
              />
            )}
          </li>
        ))}
      </ul>

      <div className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4 text-sm">
        <div className="flex justify-between text-ink-soft">
          <span>Subtotal</span>
          <span>{formatInr(order.subtotal)}</span>
        </div>
        {order.discount > 0 && (
          <div className="flex justify-between text-good">
            <span>Discount{order.coupon_code ? ` (${order.coupon_code})` : ""}</span>
            <span>−{formatInr(order.discount)}</span>
          </div>
        )}
        <div className="flex justify-between text-ink-soft">
          <span>Tax</span>
          <span>{formatInr(order.cgst_amount + order.sgst_amount + order.igst_amount)}</span>
        </div>
        <div className="mt-1 flex justify-between border-t border-line pt-1 text-base font-semibold text-ink">
          <span>Total</span>
          <span>{formatInr(order.total)}</span>
        </div>
      </div>

      <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
        <h2 className="font-medium text-ink">Status history</h2>
        <ul className="flex flex-col gap-1 text-ink-soft">
          {order.status_history.map((log, i) => (
            <li key={i} className="flex justify-between">
              <span>{STATUS_LABEL[log.status] ?? log.status}</span>
              <span>{new Date(log.changed_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}</span>
            </li>
          ))}
        </ul>
      </div>

      {CANCELLABLE_STATUSES.has(order.status) && (
        <button
          type="button"
          onClick={handleCancel}
          disabled={isCancelling}
          className="self-start rounded-md border border-danger px-4 py-2 text-sm font-medium text-danger disabled:opacity-50"
        >
          {isCancelling ? "Cancelling…" : "Cancel Order"}
        </button>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}

function ReturnRequestForm({ orderId, orderItemId, onDone }: { orderId: string; orderItemId: string; onDone: () => void }) {
  const [reason, setReason] = useState<ReturnReason>("size_fit");
  const [photo, setPhoto] = useState<File | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function handleSubmit() {
    setIsSubmitting(true);
    setError(null);
    try {
      await requestReturn({ orderId, orderItemId, reason, photo });
      setDone(true);
    } catch (err) {
      setError(errorMessage(err, "Could not submit this request."));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (done) {
    return <p className="w-full text-sm text-good">Return request submitted — we&rsquo;ll review it shortly.</p>;
  }

  return (
    <div className="flex w-full flex-col gap-2 border-t border-line pt-3">
      <select value={reason} onChange={(e) => setReason(e.target.value as ReturnReason)} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm">
        {RETURN_REASONS.map((r) => (
          <option key={r.value} value={r.value}>
            {r.label}
          </option>
        ))}
      </select>
      <input type="file" accept="image/*" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} className="text-xs text-ink-soft" />
      <div className="flex gap-2">
        <button type="button" onClick={handleSubmit} disabled={isSubmitting} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
          {isSubmitting ? "Submitting…" : "Submit request"}
        </button>
        <button type="button" onClick={onDone} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
          Cancel
        </button>
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}
