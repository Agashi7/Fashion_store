"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { Thumb } from "@/components/admin/Thumb";
import { listReturns, resolveReturn } from "@/lib/api/admin-returns";
import type { RefundType, Return, ReturnStatus } from "@/lib/api/admin-returns";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatDate, formatInr } from "@/lib/format";
import { CustomerName } from "@/components/admin/CustomerName";

const STATUS_LABEL: Record<ReturnStatus, string> = {
  requested: "Requested",
  approved: "Approved",
  rejected: "Rejected",
  refunded: "Refunded",
};
// Same semantic-color convention as every other admin status pill:
// neutral/accent while actionable, good once resolved in the customer's
// favor, danger when rejected. "approved" is schema-defined but never
// actually reached by the live resolve flow (both refund paths complete
// straight to "refunded") — kept for completeness, not because it shows
// up in real data today.
const STATUS_STYLE: Record<ReturnStatus, string> = {
  requested: "bg-accent/10 text-accent",
  approved: "bg-accent/10 text-accent",
  rejected: "bg-danger/10 text-danger",
  refunded: "bg-good-soft text-good",
};
const STATUS_TABS: (ReturnStatus | "all")[] = ["all", "requested", "approved", "rejected", "refunded"];
const REASON_LABEL: Record<string, string> = {
  size_fit: "Size / fit issue",
  damaged: "Item arrived damaged",
  wrong_item: "Wrong item received",
  quality_issue: "Quality issue",
  changed_mind: "Changed their mind",
  other: "Other",
};
const PAGE_SIZE = 10;

function lineItemFor(ordersById: Record<string, Order>, ret: Return) {
  return ordersById[ret.order_id]?.items.find((i) => i.id === ret.order_item_id);
}

export default function ReturnsPage() {
  const [statusTab, setStatusTab] = useState<ReturnStatus | "all">("requested");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);

  const [returns, setReturns] = useState<Return[] | null>(null);
  // ReturnOut only carries order_id/order_item_id — the admin orders
  // list (F6) already has everything else (product name/image, customer,
  // pricing) needed to show a useful queue, so it's reused here rather
  // than adding new fields to the backend for it.
  const [ordersById, setOrdersById] = useState<Record<string, Order>>({});
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [returnRows, orders] = await Promise.all([listReturns(), listAdminOrders()]);
    setReturns(returnRows);
    setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // logistics page for why. `load()` stays for reuse from row actions.
  // Always fetches every status (not just the active tab) — the KPI row
  // below needs real totals across all of them, and status filtering
  // happens client-side so switching tabs doesn't need a re-fetch.
  useEffect(() => {
    Promise.all([listReturns(), listAdminOrders()])
      .then(([returnRows, orders]) => {
        setReturns(returnRows);
        setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
      })
      .catch((err) => setError(errorMessage(err)));
  }, []);

  // A refund amount is never stored on the return itself (see backend
  // returns/models.py's own note) — it's the same price_at_purchase *
  // quantity the reporting module recomputes, already sitting right here
  // in the matched order line item.
  const kpis = useMemo(() => {
    if (!returns) return null;
    const refunded = returns.filter((r) => r.status === "refunded");
    const totalRefunded = refunded.reduce((sum, r) => sum + (lineItemFor(ordersById, r)?.line_total ?? 0), 0);
    return {
      total: returns.length,
      pending: returns.filter((r) => r.status === "requested").length,
      refunded: refunded.length,
      totalRefunded,
    };
  }, [returns, ordersById]);

  const rows = useMemo(() => {
    if (!returns) return null;
    const statusFiltered = statusTab === "all" ? returns : returns.filter((r) => r.status === statusTab);
    const q = search.trim().toLowerCase();
    if (!q) return statusFiltered;
    return statusFiltered.filter((r) => {
      const order = ordersById[r.order_id];
      const item = lineItemFor(ordersById, r);
      return (
        r.order_id.toLowerCase().includes(q) ||
        (order?.customer_name ?? "").toLowerCase().includes(q) ||
        (item?.product_name ?? "").toLowerCase().includes(q)
      );
    });
  }, [returns, statusTab, search, ordersById]);

  // A new tab/search invalidates the current page — adjusted here, at
  // render time (same pattern as the Customers page's own search-reset).
  const pageSignature = `${statusTab}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  return (
    // No page-level <h1> — the admin topbar already shows "Returns" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total requests" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Pending" value={kpis ? String(kpis.pending) : "…"} />
        <StatCard label="Refunded" value={kpis ? String(kpis.refunded) : "…"} />
        <StatCard label="Total refunded" value={kpis ? formatInr(kpis.totalRefunded) : "…"} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1 rounded-md border border-line bg-surface p-1">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab}
              type="button"
              onClick={() => setStatusTab(tab)}
              className={`rounded px-3 py-1.5 text-xs font-medium ${
                statusTab === tab ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
              }`}
            >
              {tab === "all" ? "All" : STATUS_LABEL[tab]}
            </button>
          ))}
        </div>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by order, customer, or product…"
          className="w-64 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
        />
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No return requests match this filter.</p>}

      {rows && rows.length > 0 && (
        <>
          <ul className="flex flex-col gap-3">
            {pageRows.map((r) => (
              <ReturnRow key={r.id} ret={r} order={ordersById[r.order_id]} onSaved={load} />
            ))}
          </ul>
          <div className="rounded-lg border border-line bg-surface">
            <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
          </div>
        </>
      )}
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
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-3">
          <Thumb url={item?.product_image_url} alt={item?.product_name ?? "Item"} />
          <div className="flex flex-col gap-0.5">
            <span className="text-ink">{item ? item.product_name : "Item"}</span>
            <span className="text-xs text-ink-soft">
              {item ? `${item.size} / ${item.color} · ` : ""}
              {order ? <CustomerName name={order.customer_name} className="" /> : "Unknown customer"} ·{" "}
              <Link href={`/admin/orders/${ret.order_id}`} className="underline">
                Order #{ret.order_id.slice(0, 8).toUpperCase()}
              </Link>
            </span>
          </div>
        </div>
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[ret.status]}`}>
          {STATUS_LABEL[ret.status]}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-soft">
        <span>Reason: {REASON_LABEL[ret.reason] ?? ret.reason}</span>
        <span>Requested {formatDate(ret.requested_at)}</span>
        {ret.status === "refunded" && item && <span className="font-medium text-good">Refunded {formatInr(item.line_total)}</span>}
        {ret.photo_url && (
          <a href={ret.photo_url} target="_blank" rel="noreferrer" className="text-accent underline">
            View photo
          </a>
        )}
      </div>

      {ret.resolution_note && <p className="text-xs text-ink-soft">Note: {ret.resolution_note}</p>}
      {ret.gateway_refund_id && (
        <p className="text-xs text-ink-soft">
          Gateway refund ref: <span className="font-mono">{ret.gateway_refund_id}</span>
        </p>
      )}

      {ret.status === "requested" && (
        <div className="flex flex-col gap-2 border-t border-line pt-3">
          <div className="flex flex-wrap gap-2">
            {/* w-full: a real pre-existing bug found while redesigning this
                card — this select's longest option text (the "Default…"
                placeholder) has no width constraint, so on a phone-width
                screen the unconstrained <select> forces the whole page to
                scroll horizontally. Fixed here since this phase touches
                this exact card. */}
            <select
              value={refundType}
              onChange={(e) => setRefundType(e.target.value as RefundType | "")}
              className="w-full rounded-md border border-line bg-bg px-2 py-1.5 text-xs sm:w-auto"
            >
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
