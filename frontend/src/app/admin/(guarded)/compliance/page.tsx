"use client";

import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { anonymizeDataRequest, exportDataRequest, listDataRequestsAdmin, rejectDataRequest } from "@/lib/api/admin-compliance";
import type { DataRequest, DataRequestStatus } from "@/lib/api/admin-compliance";
import { getCustomer } from "@/lib/api/admin-customers";
import type { CustomerDetail } from "@/lib/api/admin-customers";
import { errorMessage } from "@/lib/api/error-message";

const STATUS_LABEL: Record<DataRequestStatus, string> = { pending: "Pending", completed: "Completed", rejected: "Rejected" };
// Same semantic-color convention as every other admin status pill:
// neutral/accent while actionable, good once resolved, danger when
// rejected. A pending-and-overdue request additionally gets its own
// danger-tinted "· overdue" suffix (DPDP's real 30-day SLA), not a
// separate status of its own.
const STATUS_STYLE: Record<DataRequestStatus, string> = {
  pending: "bg-accent/10 text-accent",
  completed: "bg-good-soft text-good",
  rejected: "bg-danger/10 text-danger",
};
const STATUS_TABS: (DataRequestStatus | "all")[] = ["all", "pending", "completed", "rejected"];
const TYPE_LABEL: Record<string, string> = { export: "Data export", deletion: "Account deletion" };
const PAGE_SIZE = 10;

// Owner-only on the backend (require_owner) — an export hands over a
// customer's full profile/orders/reviews, and a deletion is a one-way
// anonymisation.
export default function CompliancePage() {
  const [statusTab, setStatusTab] = useState<DataRequestStatus | "all">("pending");
  const [typeFilter, setTypeFilter] = useState<"all" | "export" | "deletion">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);

  const [requests, setRequests] = useState<DataRequest[] | null>(null);
  // DataRequestOut only carries customer_id — batched once, up front,
  // into a real name/phone lookup keyed by id, rather than a per-row
  // fetch on mount (the original page's own approach) or fetching the
  // entire, separately-paginated customer list for what's usually a
  // handful of requests.
  const [customersById, setCustomersById] = useState<Record<string, CustomerDetail>>({});
  // The "overdue" comparison is measured against — captured once per
  // real fetch rather than relying on each DataRequestOut's own
  // `is_overdue` (computed server-side at response time, so it can't
  // drift as the page sits open, but a client-computed cutoff needs
  // its own fixed reference point for the same reason every other
  // redesigned admin page this run captures one).
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    const reqs = await listDataRequestsAdmin();
    setRequests(reqs);
    setFetchedAt(Date.now());
    const uniqueIds = Array.from(new Set(reqs.map((r) => r.customer_id)));
    const customers = await Promise.all(uniqueIds.map((id) => getCustomer(id).catch(() => null)));
    setCustomersById((prev) => {
      const next = { ...prev };
      uniqueIds.forEach((id, i) => {
        const customer = customers[i];
        if (customer) next[id] = customer;
      });
      return next;
    });
  }

  // Direct .then()/.catch() chain, not a call to `load()` — calling a
  // locally-declared async function from an effect trips
  // react-hooks/set-state-in-effect regardless of it being async.
  // `load()` stays for reuse from the row actions' onSaved callback.
  // Always fetches every status (not just the active tab) — the KPI
  // row below needs real totals across all of them, and status
  // filtering happens client-side so switching tabs doesn't need a
  // re-fetch.
  useEffect(() => {
    listDataRequestsAdmin()
      .then(async (reqs) => {
        setRequests(reqs);
        setFetchedAt(Date.now());
        const uniqueIds = Array.from(new Set(reqs.map((r) => r.customer_id)));
        const customers = await Promise.all(uniqueIds.map((id) => getCustomer(id).catch(() => null)));
        const map: Record<string, CustomerDetail> = {};
        uniqueIds.forEach((id, i) => {
          const customer = customers[i];
          if (customer) map[id] = customer;
        });
        setCustomersById(map);
      })
      .catch((err) => setError(errorMessage(err, "Could not load data requests — you may not have permission.")));
  }, []);

  const kpis = useMemo(() => {
    if (!requests) return null;
    const pending = requests.filter((r) => r.status === "pending");
    return {
      total: requests.length,
      pending: pending.length,
      overdue: pending.filter((r) => r.is_overdue).length,
      completed: requests.filter((r) => r.status === "completed").length,
    };
  }, [requests]);

  const rows = useMemo(() => {
    if (!requests) return null;
    let filtered = statusTab === "all" ? requests : requests.filter((r) => r.status === statusTab);
    if (typeFilter !== "all") filtered = filtered.filter((r) => r.type === typeFilter);
    const q = search.trim().toLowerCase();
    if (q) {
      filtered = filtered.filter((r) => {
        const customer = customersById[r.customer_id];
        return (customer?.name ?? "").toLowerCase().includes(q) || (customer?.phone ?? "").toLowerCase().includes(q);
      });
    }
    return filtered;
  }, [requests, statusTab, typeFilter, search, customersById]);

  // A new tab/filter/search invalidates the current page — adjusted
  // here, at render time (same pattern as the Customers page's own
  // search-reset).
  const pageSignature = `${statusTab}|${typeFilter}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  return (
    // No page-level <h1> — the admin topbar already shows "Compliance"
    // for this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total requests" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Pending" value={kpis ? String(kpis.pending) : "…"} />
        <StatCard label="Overdue" value={kpis ? String(kpis.overdue) : "…"} />
        <StatCard label="Completed" value={kpis ? String(kpis.completed) : "…"} />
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

        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by customer name or phone…"
            className="w-64 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
          />
          <select value={typeFilter} onChange={(e) => setTypeFilter(e.target.value as "all" | "export" | "deletion")} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
            <option value="all">All types</option>
            <option value="export">Data export</option>
            <option value="deletion">Account deletion</option>
          </select>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No requests match this filter.</p>}

      {rows && rows.length > 0 && fetchedAt != null && (
        <>
          {/* Inline export/anonymize/reject actions don't compress into
              a compact table row — a card list at every width, same
              choice already made for Returns/Logistics/Reviews. */}
          <ul className="flex flex-col gap-3">
            {pageRows.map((request) => (
              <RequestRow key={request.id} request={request} customer={customersById[request.customer_id]} onSaved={load} />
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

function RequestRow({
  request,
  customer,
  onSaved,
}: {
  request: DataRequest;
  customer: CustomerDetail | undefined;
  onSaved: () => Promise<void>;
}) {
  const [busy, setBusy] = useState<"export" | "anonymize" | "reject" | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleExport() {
    setBusy("export");
    setError(null);
    try {
      const url = await exportDataRequest(request.id);
      window.open(url, "_blank");
      // A pentest pass found this object URL was never released — a
      // full customer data dump stayed resident in this tab's memory
      // until the tab closed. A short delay (not an immediate revoke)
      // leaves the just-opened tab time to finish loading it first.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not export this customer's data."));
    } finally {
      setBusy(null);
    }
  }

  async function handleAnonymize() {
    setBusy("anonymize");
    setError(null);
    try {
      await anonymizeDataRequest(request.id);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not anonymize this customer's account."));
    } finally {
      setBusy(null);
    }
  }

  async function handleReject() {
    if (!reason) return;
    setBusy("reject");
    setError(null);
    try {
      await rejectDataRequest(request.id, reason);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, "Could not reject this request."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-ink">{TYPE_LABEL[request.type]}</span>
          <span className="text-xs text-ink-soft">{customer ? `${customer.name ?? customer.phone} (${customer.phone})` : request.customer_id}</span>
        </div>
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[request.status]}`}>
          {STATUS_LABEL[request.status]}
          {request.is_overdue && request.status === "pending" ? " · overdue" : ""}
        </span>
      </div>

      <div className="flex flex-wrap gap-3 text-xs text-ink-soft">
        <span>Requested {new Date(request.requested_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
        <span className={request.is_overdue && request.status === "pending" ? "font-medium text-danger" : ""}>
          Due {new Date(request.due_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
        </span>
      </div>

      {request.resolution_note && <p className="text-xs text-ink-soft">Note: {request.resolution_note}</p>}

      {request.status === "pending" && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-2">
          {request.type === "export" ? (
            <button type="button" onClick={handleExport} disabled={busy !== null} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
              {busy === "export" ? "Exporting…" : "Export & complete"}
            </button>
          ) : (
            <button type="button" onClick={handleAnonymize} disabled={busy !== null} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
              {busy === "anonymize" ? "Anonymizing…" : "Anonymize & complete"}
            </button>
          )}
          <input
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="Rejection reason"
            className="w-full min-w-[140px] flex-1 rounded-md border border-line bg-bg px-2 py-1.5 text-xs sm:w-auto"
          />
          <button type="button" onClick={handleReject} disabled={busy !== null || !reason} className="rounded-md border border-danger px-3 py-1.5 text-xs font-medium text-danger disabled:opacity-50">
            {busy === "reject" ? "Rejecting…" : "Reject"}
          </button>
        </div>
      )}
      {/* A pentest pass found a lost/interrupted download (closed tab,
          dropped connection) after the first successful export had no
          way back — this button only ever showed for a still-pending
          request, and the backend 409'd on every retry once completed.
          The backend now treats a completed export request as
          re-downloadable; this just needed a way to trigger it. */}
      {request.status === "completed" && request.type === "export" && (
        <div className="flex items-center gap-2 border-t border-line pt-2">
          <button type="button" onClick={handleExport} disabled={busy !== null} className="rounded-md border border-accent px-3 py-1.5 text-xs font-medium text-accent disabled:opacity-50">
            {busy === "export" ? "Downloading…" : "Re-download export"}
          </button>
        </div>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}
