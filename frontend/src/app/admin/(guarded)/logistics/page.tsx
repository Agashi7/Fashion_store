"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listRemittances, markCollected, recordRemittance } from "@/lib/api/admin-logistics";
import type { CODRemittance, CODRemittanceStatus } from "@/lib/api/admin-logistics";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

const STATUS_LABEL: Record<CODRemittanceStatus, string> = {
  pending: "Pending",
  collected: "Collected",
  remitted: "Remitted",
  discrepancy: "Discrepancy",
};

const STATUS_OPTIONS: CODRemittanceStatus[] = ["pending", "collected", "remitted", "discrepancy"];

export default function LogisticsPage() {
  const [status, setStatus] = useState<CODRemittanceStatus | "">("");
  const [remittances, setRemittances] = useState<CODRemittance[] | null>(null);
  // Keyed by order_id, for customer/shipping context CODRemittanceOut
  // doesn't itself carry — reuses the admin orders list (F6) instead of
  // adding a new backend field for it.
  const [ordersById, setOrdersById] = useState<Record<string, Order>>({});
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [remittanceRows, orders] = await Promise.all([
      listRemittances(status || undefined),
      listAdminOrders(),
    ]);
    setRemittances(remittanceRows);
    setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
  }

  // Direct .then()/.catch() chain, not a call to `load()` — calling a
  // locally-declared async function from an effect trips
  // react-hooks/set-state-in-effect regardless of it being async; see
  // the (shop)/account pages for the same pattern. `load()` stays for
  // reuse from the row actions' onSaved callback.
  useEffect(() => {
    Promise.all([listRemittances(status || undefined), listAdminOrders()])
      .then(([remittanceRows, orders]) => {
        setRemittances(remittanceRows);
        setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
      })
      .catch((err) => setError(errorMessage(err)));
  }, [status]);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">COD Reconciliation</h1>

      <select value={status} onChange={(e) => setStatus(e.target.value as CODRemittanceStatus | "")} className="max-w-xs rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
        <option value="">All statuses</option>
        {STATUS_OPTIONS.map((s) => (
          <option key={s} value={s}>
            {STATUS_LABEL[s]}
          </option>
        ))}
      </select>

      {error && <p className="text-sm text-danger">{error}</p>}
      {remittances === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {remittances?.length === 0 && <p className="text-sm text-ink-soft">No COD orders match this filter.</p>}

      <ul className="flex flex-col gap-3">
        {remittances?.map((r) => (
          <RemittanceRow key={r.id} remittance={r} order={ordersById[r.order_id]} onSaved={load} />
        ))}
      </ul>
    </div>
  );
}

function RemittanceRow({ remittance, order, onSaved }: { remittance: CODRemittance; order: Order | undefined; onSaved: () => Promise<void> }) {
  const [collectedAmount, setCollectedAmount] = useState(String(remittance.expected_amount));
  const [courierPartner, setCourierPartner] = useState(order?.courier_partner ?? "");
  const [remittedAmount, setRemittedAmount] = useState(String(remittance.collected_amount ?? ""));
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleMarkCollected() {
    setIsSaving(true);
    setError(null);
    try {
      await markCollected(remittance.order_id, Number(collectedAmount), courierPartner || undefined);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not record this collection."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleRecordRemittance() {
    setIsSaving(true);
    setError(null);
    try {
      await recordRemittance(remittance.order_id, Number(remittedAmount));
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not record this remittance."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <li className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <Link href={`/admin/orders/${remittance.order_id}`} className="font-mono text-ink hover:underline">
            {remittance.order_id.slice(0, 8)}
          </Link>
          {order && (
            <span className="text-xs text-ink-soft">
              {order.customer_name} · {order.shipping_address.city}
            </span>
          )}
        </div>
        <span
          className={`rounded-full px-2.5 py-1 text-xs ${
            remittance.status === "discrepancy"
              ? "bg-danger/10 text-danger"
              : remittance.status === "remitted"
                ? "bg-good-soft text-good"
                : "border border-line text-ink-soft"
          }`}
        >
          {STATUS_LABEL[remittance.status]}
        </span>
      </div>

      <div className="flex flex-wrap gap-4 text-xs text-ink-soft">
        <span>Expected {formatInr(remittance.expected_amount)}</span>
        {remittance.collected_amount !== null && <span>Collected {formatInr(remittance.collected_amount)}</span>}
        {remittance.remitted_amount !== null && <span>Remitted {formatInr(remittance.remitted_amount)}</span>}
        {remittance.courier_partner && <span>Courier: {remittance.courier_partner}</span>}
      </div>

      {remittance.status === "pending" && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
          <input
            type="number"
            value={collectedAmount}
            onChange={(e) => setCollectedAmount(e.target.value)}
            className="w-28 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
            placeholder="Amount"
          />
          <input
            value={courierPartner}
            onChange={(e) => setCourierPartner(e.target.value)}
            placeholder="Courier (optional)"
            className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
          />
          <button type="button" onClick={handleMarkCollected} disabled={isSaving || !collectedAmount} className="rounded-md bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink disabled:opacity-50">
            {isSaving ? "Saving…" : "Mark collected"}
          </button>
        </div>
      )}

      {(remittance.status === "collected" || remittance.status === "discrepancy") && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
          <input
            type="number"
            value={remittedAmount}
            onChange={(e) => setRemittedAmount(e.target.value)}
            className="w-28 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
            placeholder="Amount"
          />
          <button type="button" onClick={handleRecordRemittance} disabled={isSaving || !remittedAmount} className="rounded-md border border-accent px-3 py-1.5 text-sm font-medium text-accent disabled:opacity-50">
            {isSaving ? "Saving…" : "Record remittance"}
          </button>
        </div>
      )}

      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}
