"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listReturns, resolveReturn } from "@/lib/api/admin-returns";
import type { RefundType, Return, ReturnStatus } from "@/lib/api/admin-returns";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";

const STATUS_LABEL: Record<ReturnStatus, string> = {
  requested: "Requested",
  approved: "Approved",
  rejected: "Rejected",
  refunded: "Refunded",
};
const STATUS_OPTIONS: ReturnStatus[] = ["requested", "approved", "rejected", "refunded"];
const REASON_LABEL: Record<string, string> = {
  size_fit: "Size / fit issue",
  damaged: "Item arrived damaged",
  wrong_item: "Wrong item received",
  quality_issue: "Quality issue",
  changed_mind: "Changed their mind",
  other: "Other",
};

export default function ReturnsPage() {
  const [status, setStatus] = useState<ReturnStatus | "">("requested");
  const [returns, setReturns] = useState<Return[] | null>(null);
  // ReturnOut only carries order_id/order_item_id — the admin orders
  // list (F6) already has everything else (product name, customer,
  // pricing) needed to show a useful queue, so it's reused here rather
  // than adding new fields to the backend for it.
  const [ordersById, setOrdersById] = useState<Record<string, Order>>({});
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [returnRows, orders] = await Promise.all([listReturns(status || undefined), listAdminOrders()]);
    setReturns(returnRows);
    setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // logistics page for why. `load()` stays for reuse from row actions.
  useEffect(() => {
    Promise.all([listReturns(status || undefined), listAdminOrders()])
      .then(([returnRows, orders]) => {
        setReturns(returnRows);
        setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
      })
      .catch((err) => setError(errorMessage(err)));
  }, [status]);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Returns &amp; Exchanges</h1>

      <select value={status} onChange={(e) => setStatus(e.target.value as ReturnStatus | "")} className="max-w-xs rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
        <option value="">All statuses</option>
        {STATUS_OPTIONS.map((s) => (
          <option key={s} value={s}>
            {STATUS_LABEL[s]}
          </option>
        ))}
      </select>

      {error && <p className="text-sm text-danger">{error}</p>}
      {returns === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {returns?.length === 0 && <p className="text-sm text-ink-soft">No return requests match this filter.</p>}

      <ul className="flex flex-col gap-3">
        {returns?.map((r) => (
          <ReturnRow key={r.id} ret={r} order={ordersById[r.order_id]} onSaved={load} />
        ))}
      </ul>
    </div>
  );
}

function ReturnRow({ ret, order, onSaved }: { ret: Return; order: Order | undefined; onSaved: () => Promise<void> }) {
  const item = order?.items.find((i) => i.id === ret.order_item_id);
  const [refundType, setRefundType] = useState<RefundType | "">("");
  const [note, setNote] = useState("");
  const [isSaving, setIsSaving] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleResolve(approve: boolean) {
    setIsSaving(approve ? "approve" : "reject");
    setError(null);
    try {
      await resolveReturn(ret.id, { approve, refundType: refundType || undefined, note: note || undefined });
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not resolve this request."));
    } finally {
      setIsSaving(null);
    }
  }

  return (
    <li className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-ink">{item ? item.product_name : "Item"}</span>
          <span className="text-xs text-ink-soft">
            {item ? `${item.size} / ${item.color} · ` : ""}
            {order?.customer_name ?? "Unknown customer"} ·{" "}
            <Link href={`/admin/orders/${ret.order_id}`} className="underline">
              Order {ret.order_id.slice(0, 8)}
            </Link>
          </span>
        </div>
        <span className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-soft">{STATUS_LABEL[ret.status]}</span>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-soft">
        <span>Reason: {REASON_LABEL[ret.reason] ?? ret.reason}</span>
        <span>Requested {new Date(ret.requested_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
        {ret.photo_url && (
          <a href={ret.photo_url} target="_blank" rel="noreferrer" className="text-accent underline">
            View photo
          </a>
        )}
      </div>

      {ret.resolution_note && <p className="text-xs text-ink-soft">Note: {ret.resolution_note}</p>}

      {ret.status === "requested" && (
        <div className="flex flex-col gap-2 border-t border-line pt-3">
          <div className="flex flex-wrap gap-2">
            <select value={refundType} onChange={(e) => setRefundType(e.target.value as RefundType | "")} className="rounded-md border border-line bg-bg px-2 py-1.5 text-xs">
              <option value="">Default refund type (gateway if prepaid, store credit if COD)</option>
              <option value="gateway_refund">Gateway refund</option>
              <option value="store_credit">Store credit</option>
            </select>
          </div>
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note to customer (optional)" className="rounded-md border border-line bg-bg px-2 py-1.5 text-xs" />
          <div className="flex gap-2">
            <button type="button" onClick={() => handleResolve(true)} disabled={isSaving !== null} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
              {isSaving === "approve" ? "Approving…" : "Approve & refund"}
            </button>
            <button type="button" onClick={() => handleResolve(false)} disabled={isSaving !== null} className="rounded-md border border-danger px-3 py-1.5 text-xs font-medium text-danger disabled:opacity-50">
              {isSaving === "reject" ? "Rejecting…" : "Reject"}
            </button>
          </div>
        </div>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}
