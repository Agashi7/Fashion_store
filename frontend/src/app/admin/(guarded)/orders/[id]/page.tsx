"use client";

import { use, useEffect, useState } from "react";
import {
  ALLOWED_NEXT_STATUSES,
  assignCourier,
  fetchOrderDocument,
  getAdminOrder,
  updateOrderStatus,
} from "@/lib/api/admin-orders";
import type { AdminDocument, CourierAssignInput, Order, OrderStatus } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { OrderStatusPill, PAYMENT_STATUS_LABEL } from "@/components/admin/OrderStatusPill";
import { formatDateTime, formatInr, isPhoneLike, paymentTypeLabel } from "@/lib/format";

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

const DOCUMENTS: { key: AdminDocument; label: string }[] = [
  { key: "invoice", label: "Invoice" },
  { key: "packing-slip", label: "Packing slip" },
  { key: "shipping-label", label: "Shipping label" },
];

export default function AdminOrderDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [order, setOrder] = useState<Order | null | undefined>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getAdminOrder(id)
      .then((o) => setOrder(o ?? undefined))
      .catch((err) => setError(errorMessage(err, "Could not load this order.")));
  }, [id]);

  async function reload() {
    const updated = await getAdminOrder(id);
    setOrder(updated ?? undefined);
  }

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (order === null) return <p className="text-sm text-ink-soft">Loading…</p>;
  if (order === undefined) return <p className="text-sm text-danger">Order not found.</p>;

  // A guest's "name" is their phone number (the API falls back to it), which
  // used to print twice — as the heading and again as the contact line.
  const nameIsPhone = isPhoneLike(order.customer_name);
  const taxLines =
    order.tax_type === "inter_state"
      ? [["IGST", order.igst_amount]]
      : [["CGST", order.cgst_amount], ["SGST", order.sgst_amount]];

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <h2 className="text-lg font-semibold text-ink">
            Order <span className="font-mono">{order.id.slice(0, 8)}</span>
          </h2>
          <span className="text-xs text-ink-soft">Placed {formatDateTime(order.created_at)}</span>
        </div>
        <OrderStatusPill status={order.status} />
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_22rem] lg:items-start">
        <div className="flex flex-col gap-5">
          <ul className="flex flex-col gap-2">
            {order.items.map((item) => (
              <li key={item.id} className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface p-4 text-sm">
                <div className="flex flex-col gap-0.5">
                  <span className="text-ink">{item.product_name}</span>
                  <span className="text-xs text-ink-soft">
                    {item.size} / {item.color} · Qty {item.quantity}
                  </span>
                </div>
                <span className="font-semibold text-ink">{formatInr(item.line_total)}</span>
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
            {taxLines.map(([label, amount]) => (
              <div key={label as string} className="flex justify-between text-ink-soft">
                <span>{label}</span>
                <span>{formatInr(amount as number)}</span>
              </div>
            ))}
            <div className="mt-1 flex justify-between border-t border-line pt-2 text-base font-semibold text-ink">
              <span>Total</span>
              <span>{formatInr(order.total)}</span>
            </div>
            {order.wallet_amount_used > 0 && (
              <div className="flex justify-between text-xs text-ink-soft">
                <span>Paid from wallet</span>
                <span>−{formatInr(order.wallet_amount_used)}</span>
              </div>
            )}
            <div className="mt-1 flex justify-between text-xs text-ink-soft">
              <span>Payment</span>
              <span>
                {order.payment_type ? paymentTypeLabel(order.payment_type) : "—"}
                {order.payment_status
                  ? ` · ${
                      order.payment_status === "pending" && order.payment_type === "cod"
                        ? // Unpaid COD is the normal state until the courier collects.
                          order.status === "delivered"
                          ? "awaiting cash collection"
                          : "due on delivery"
                        : (PAYMENT_STATUS_LABEL[order.payment_status] ?? order.payment_status).toLowerCase()
                    }`
                  : ""}
              </span>
            </div>
          </div>

          <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
            <h3 className="font-medium text-ink">Status history</h3>
            <ul className="flex flex-col gap-1 text-ink-soft">
              {order.status_history.map((log, i) => (
                <li key={i} className="flex justify-between gap-3">
                  <span>
                    {STATUS_LABEL[log.status] ?? log.status}
                    {log.note ? ` — ${log.note}` : ""}
                  </span>
                  <span className="shrink-0">{formatDateTime(log.changed_at)}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>

        <div className="flex flex-col gap-5">
          <div className="rounded-lg border border-line bg-surface p-4 text-sm">
            <h3 className="mb-2 font-medium text-ink">Customer</h3>
            <p className="text-ink">{nameIsPhone ? "Guest customer" : order.customer_name}</p>
            <p className="text-ink-soft">{order.customer_phone ?? "No phone on file"}</p>
          </div>
          <div className="rounded-lg border border-line bg-surface p-4 text-sm">
            <h3 className="mb-2 font-medium text-ink">Ship to</h3>
            <p className="text-ink-soft">
              {order.shipping_address.line1}
              {order.shipping_address.line2 ? `, ${order.shipping_address.line2}` : ""}
              {order.shipping_address.landmark ? ` (near ${order.shipping_address.landmark})` : ""}, {order.shipping_address.city},{" "}
              {order.shipping_address.state} — {order.shipping_address.pincode}
            </p>
          </div>
          <StatusUpdateForm order={order} onUpdated={reload} />
          <CourierForm order={order} onUpdated={reload} />
          <DocumentDownloads orderId={order.id} />
        </div>
      </div>
    </div>
  );
}

function StatusUpdateForm({ order, onUpdated }: { order: Order; onUpdated: () => Promise<void> }) {
  const nextStatuses = ALLOWED_NEXT_STATUSES[order.status] ?? [];
  const [nextStatus, setNextStatus] = useState<OrderStatus | "">(nextStatuses[0] ?? "");
  const [note, setNote] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Render-time reset when the order (and so its allowed next statuses)
  // changes underneath this form — same pattern as PurchasePanel's
  // variant reset, not a useEffect.
  const [seededFor, setSeededFor] = useState(order.status);
  if (seededFor !== order.status) {
    setSeededFor(order.status);
    setNextStatus((ALLOWED_NEXT_STATUSES[order.status] ?? [])[0] ?? "");
    setNote("");
  }

  if (nextStatuses.length === 0) {
    return (
      <div className="rounded-lg border border-line bg-surface p-4 text-sm text-ink-soft">
        This order is in a final state — no further status changes are possible.
      </div>
    );
  }

  async function handleSubmit() {
    if (!nextStatus) return;
    setIsSubmitting(true);
    setError(null);
    try {
      await updateOrderStatus(order.id, nextStatus, note || undefined);
      await onUpdated();
    } catch (err) {
      setError(errorMessage(err, "Could not update the status."));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-medium text-ink">Update status</h2>
      <div className="flex flex-wrap gap-2">
        <select
          value={nextStatus}
          onChange={(e) => setNextStatus(e.target.value as OrderStatus)}
          className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        >
          {nextStatuses.map((s) => (
            <option key={s} value={s}>
              {STATUS_LABEL[s]}
            </option>
          ))}
        </select>
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Note (optional)"
          className="flex-1 min-w-[160px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
        <button
          type="button"
          onClick={handleSubmit}
          disabled={isSubmitting}
          className="rounded-md bg-accent px-4 py-1.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
        >
          {isSubmitting ? "Updating…" : "Update"}
        </button>
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}

function CourierForm({ order, onUpdated }: { order: Order; onUpdated: () => Promise<void> }) {
  const [form, setForm] = useState<CourierAssignInput>({
    courier_partner: order.courier_partner ?? "",
    tracking_number: order.tracking_number ?? "",
    awb_number: order.awb_number ?? "",
  });
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  async function handleSubmit() {
    setIsSubmitting(true);
    setError(null);
    setSaved(false);
    try {
      await assignCourier(order.id, form);
      await onUpdated();
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err, "Could not save courier details."));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-medium text-ink">Courier</h2>
      <div className="flex flex-wrap gap-2">
        <input
          value={form.courier_partner}
          onChange={(e) => setForm({ ...form, courier_partner: e.target.value })}
          placeholder="Courier partner"
          className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
        <input
          value={form.tracking_number ?? ""}
          onChange={(e) => setForm({ ...form, tracking_number: e.target.value })}
          placeholder="Tracking number"
          className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
        <input
          value={form.awb_number ?? ""}
          onChange={(e) => setForm({ ...form, awb_number: e.target.value })}
          placeholder="AWB number"
          className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
        />
        <button
          type="button"
          onClick={handleSubmit}
          disabled={isSubmitting || !form.courier_partner}
          className="rounded-md border border-accent px-4 py-1.5 text-sm font-medium text-accent disabled:opacity-50"
        >
          {isSubmitting ? "Saving…" : "Save"}
        </button>
      </div>
      {saved && !error && <p className="text-xs text-good">Saved.</p>}
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}

function DocumentDownloads({ orderId }: { orderId: string }) {
  const [busy, setBusy] = useState<AdminDocument | null>(null);
  const [error, setError] = useState<string | null>(null);

  // The PDF endpoints need the staff Bearer token, so these can't be
  // plain <a href> links — fetched as a blob and opened as an object URL
  // instead (see lib/api/admin-orders.ts's fetchOrderDocument).
  async function handleOpen(doc: AdminDocument) {
    setBusy(doc);
    setError(null);
    try {
      const url = await fetchOrderDocument(orderId, doc);
      window.open(url, "_blank");
    } catch (err) {
      setError(errorMessage(err, "Could not generate this document."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-medium text-ink">Documents</h2>
      <div className="flex flex-wrap gap-2">
        {DOCUMENTS.map((doc) => (
          <button
            key={doc.key}
            type="button"
            onClick={() => handleOpen(doc.key)}
            disabled={busy !== null}
            className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent disabled:opacity-50"
          >
            {busy === doc.key ? "Opening…" : doc.label}
          </button>
        ))}
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}
