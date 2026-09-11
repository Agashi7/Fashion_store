"use client";

import { useEffect, useState } from "react";
import {
  anonymizeDataRequest,
  exportDataRequest,
  listDataRequestsAdmin,
  rejectDataRequest,
} from "@/lib/api/admin-compliance";
import type { DataRequest, DataRequestStatus } from "@/lib/api/admin-compliance";
import { getCustomer } from "@/lib/api/admin-customers";
import { errorMessage } from "@/lib/api/error-message";

const STATUS_LABEL: Record<DataRequestStatus, string> = { pending: "Pending", completed: "Completed", rejected: "Rejected" };
const STATUS_OPTIONS: DataRequestStatus[] = ["pending", "completed", "rejected"];
const TYPE_LABEL: Record<string, string> = { export: "Data export", deletion: "Account deletion" };

// Owner-only on the backend (require_owner) — an export hands over a
// customer's full profile/orders/reviews, and a deletion is a one-way
// anonymisation.
export default function CompliancePage() {
  const [status, setStatus] = useState<DataRequestStatus | "">("pending");
  const [requests, setRequests] = useState<DataRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setRequests(await listDataRequestsAdmin(status || undefined));
  }

  useEffect(() => {
    listDataRequestsAdmin(status || undefined)
      .then(setRequests)
      .catch((err) => setError(errorMessage(err, "Could not load data requests — you may not have permission.")));
  }, [status]);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Data &amp; Privacy Requests</h1>

      <select value={status} onChange={(e) => setStatus(e.target.value as DataRequestStatus | "")} className="max-w-xs rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
        <option value="">All statuses</option>
        {STATUS_OPTIONS.map((s) => (
          <option key={s} value={s}>
            {STATUS_LABEL[s]}
          </option>
        ))}
      </select>

      {error && <p className="text-sm text-danger">{error}</p>}
      {requests === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {requests?.length === 0 && <p className="text-sm text-ink-soft">No requests match this filter.</p>}

      <ul className="flex flex-col gap-3">
        {requests?.map((r) => (
          <RequestRow key={r.id} request={r} onSaved={load} />
        ))}
      </ul>
    </div>
  );
}

function RequestRow({ request, onSaved }: { request: DataRequest; onSaved: () => Promise<void> }) {
  const [customerLabel, setCustomerLabel] = useState<string>(request.customer_id);
  const [busy, setBusy] = useState<"export" | "anonymize" | "reject" | null>(null);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getCustomer(request.customer_id)
      .then((c) => setCustomerLabel(`${c.name ?? c.phone} (${c.phone})`))
      .catch(() => {});
  }, [request.customer_id]);

  async function handleExport() {
    setBusy("export");
    setError(null);
    try {
      const url = await exportDataRequest(request.id);
      window.open(url, "_blank");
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
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-ink">{TYPE_LABEL[request.type]}</span>
          <span className="text-xs text-ink-soft">{customerLabel}</span>
        </div>
        <span
          className={`rounded-full px-2.5 py-1 text-xs ${
            request.is_overdue && request.status === "pending" ? "bg-danger/10 text-danger" : "border border-line text-ink-soft"
          }`}
        >
          {STATUS_LABEL[request.status]}
          {request.is_overdue && request.status === "pending" ? " · overdue" : ""}
        </span>
      </div>

      <div className="flex flex-wrap gap-3 text-xs text-ink-soft">
        <span>Requested {new Date(request.requested_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
        <span>Due {new Date(request.due_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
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
          <input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Rejection reason" className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1.5 text-xs" />
          <button type="button" onClick={handleReject} disabled={busy !== null || !reason} className="rounded-md border border-danger px-3 py-1.5 text-xs font-medium text-danger disabled:opacity-50">
            {busy === "reject" ? "Rejecting…" : "Reject"}
          </button>
        </div>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}
