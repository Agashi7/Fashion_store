"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { listAllRemittances, markCollected, recordRemittance } from "@/lib/api/admin-logistics";
import type { CODRemittance, CODRemittanceStatus } from "@/lib/api/admin-logistics";
import { listAdminOrders } from "@/lib/api/admin-orders";
import type { Order } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";
import { CustomerName } from "@/components/admin/CustomerName";

const STATUS_LABEL: Record<CODRemittanceStatus, string> = {
  pending: "Pending",
  collected: "Collected",
  remitted: "Remitted",
  discrepancy: "Discrepancy",
  // Set when the order is cancelled while its remittance is still
  // pending (logistics/service.py::void_pending_remittance) — a closed,
  // no-action-needed row, not a mismatch, so it gets its own muted style
  // rather than reusing "discrepancy"'s danger color.
  voided: "Voided",
};
// Same semantic-color convention as every other admin status pill:
// neutral until collected, accent while awaiting remittance, good once
// remitted, danger for a real mismatch (collected != expected), muted
// for a voided (order cancelled) row that needs no further action.
const STATUS_STYLE: Record<CODRemittanceStatus, string> = {
  pending: "border border-line text-ink-soft",
  collected: "bg-accent/10 text-accent",
  remitted: "bg-good-soft text-good",
  discrepancy: "bg-danger/10 text-danger",
  voided: "bg-line/40 text-ink-soft",
};
const STATUS_TABS: (CODRemittanceStatus | "all")[] = [
  "all",
  "pending",
  "collected",
  "discrepancy",
  "remitted",
  "voided",
];
const PAGE_SIZE = 10;

export default function LogisticsPage() {
  const [statusTab, setStatusTab] = useState<CODRemittanceStatus | "all">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);

  const [remittances, setRemittances] = useState<CODRemittance[] | null>(null);
  // Keyed by order_id, for customer/shipping context CODRemittanceOut
  // doesn't itself carry — reuses the admin orders list (F6) instead of
  // adding a new backend field for it.
  const [ordersById, setOrdersById] = useState<Record<string, Order>>({});
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const [remittanceRows, orders] = await Promise.all([listAllRemittances(), listAdminOrders()]);
    setRemittances(remittanceRows);
    setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
  }

  // Direct .then()/.catch() chain, not a call to `load()` — calling a
  // locally-declared async function from an effect trips
  // react-hooks/set-state-in-effect regardless of it being async; see
  // the (shop)/account pages for the same pattern. `load()` stays for
  // reuse from the row actions' onSaved callback. Always fetches every
  // status (not just the active tab) — the KPI row below needs real
  // totals across all of them, and status filtering happens client-side
  // so switching tabs doesn't need a re-fetch.
  useEffect(() => {
    Promise.all([listAllRemittances(), listAdminOrders()])
      .then(([remittanceRows, orders]) => {
        setRemittances(remittanceRows);
        setOrdersById(Object.fromEntries(orders.map((o) => [o.id, o])));
      })
      .catch((err) => setError(errorMessage(err)));
  }, []);

  const kpis = useMemo(() => {
    if (!remittances) return null;
    const remitted = remittances.filter((r) => r.status === "remitted");
    return {
      total: remittances.length,
      pending: remittances.filter((r) => r.status === "pending").length,
      awaitingRemittance: remittances.filter((r) => r.status === "collected").length,
      totalRemitted: remitted.reduce((sum, r) => sum + (r.remitted_amount ?? 0), 0),
    };
  }, [remittances]);

  const rows = useMemo(() => {
    if (!remittances) return null;
    const statusFiltered = statusTab === "all" ? remittances : remittances.filter((r) => r.status === statusTab);
    const q = search.trim().toLowerCase();
    if (!q) return statusFiltered;
    return statusFiltered.filter((r) => {
      const order = ordersById[r.order_id];
      return (
        r.order_id.toLowerCase().includes(q) ||
        (order?.customer_name ?? "").toLowerCase().includes(q) ||
        (r.courier_partner ?? "").toLowerCase().includes(q)
      );
    });
  }, [remittances, statusTab, search, ordersById]);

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
    // No page-level <h1> — the admin topbar already shows "COD" for this
    // route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total COD orders" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Pending collection" value={kpis ? String(kpis.pending) : "…"} />
        <StatCard label="Awaiting remittance" value={kpis ? String(kpis.awaitingRemittance) : "…"} />
        <StatCard label="Total remitted" value={kpis ? formatInr(kpis.totalRemitted) : "…"} />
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
          placeholder="Search by order, customer, or courier…"
          className="w-64 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
        />
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No COD orders match this filter.</p>}

      {rows && rows.length > 0 && (
        <>
          <ul className="flex flex-col gap-3">
            {pageRows.map((r) => (
              <RemittanceRow key={r.id} remittance={r} order={ordersById[r.order_id]} onSaved={load} />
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
          <Link href={`/admin/orders/${remittance.order_id}`} className="font-mono text-xs text-ink-soft hover:underline">
            Order #{remittance.order_id.slice(0, 8).toUpperCase()}
          </Link>
          {order && <CustomerName name={order.customer_name} />}
        </div>
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[remittance.status]}`}>
          {STATUS_LABEL[remittance.status]}
        </span>
      </div>

      <div className="flex flex-wrap gap-4 text-xs text-ink-soft">
        <span>Expected {formatInr(remittance.expected_amount)}</span>
        {remittance.collected_amount !== null && <span>Collected {formatInr(remittance.collected_amount)}</span>}
        {remittance.remitted_amount !== null && <span>Remitted {formatInr(remittance.remitted_amount)}</span>}
        {remittance.courier_partner && <span>Courier: {remittance.courier_partner}</span>}
        {order && <span>{order.shipping_address.city}</span>}
      </div>

      {remittance.status === "discrepancy" && (
        <p className="text-xs font-medium text-danger">
          The remitted amount doesn&apos;t match what was collected — re-record the correct amount below.
        </p>
      )}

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
            className="min-w-[140px] flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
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
