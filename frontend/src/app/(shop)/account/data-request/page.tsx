"use client";

import { useEffect, useState } from "react";
import { cancelDataRequest, createDataRequest, downloadMyExport, listMyDataRequests } from "@/lib/api/compliance";
import type { DataRequest, DataRequestType } from "@/lib/api/compliance";
import { errorMessage } from "@/lib/api/error-message";

const TYPE_LABEL: Record<DataRequestType, string> = {
  export: "Export my data",
  deletion: "Delete my account & data",
};

const STATUS_LABEL: Record<DataRequest["status"], string> = {
  pending: "Pending",
  completed: "Completed",
  rejected: "Rejected",
};

// DPDP (Digital Personal Data Protection Act) self-service — Module 5.4.
// The backend enforces a due-by date (`due_at`) and only staff resolve a
// request; this page just lets a shopper file one and see its status.
export default function DataRequestPage() {
  const [requests, setRequests] = useState<DataRequest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState<DataRequestType | null>(null);

  async function load() {
    try {
      setRequests(await listMyDataRequests());
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // wishlist page for why. `load()` stays for reuse from handleRequest.
  useEffect(() => {
    listMyDataRequests()
      .then(setRequests)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleRequest(type: DataRequestType) {
    setIsSubmitting(type);
    setError(null);
    try {
      await createDataRequest(type);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not submit this request — you may already have one pending."));
    } finally {
      setIsSubmitting(null);
    }
  }

  const hasPending = (type: DataRequestType) => requests?.some((r) => r.type === type && r.status === "pending") ?? false;

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <h1 className="font-serif text-xl font-semibold text-ink">Data &amp; Privacy</h1>
      <p className="text-sm text-ink-soft">
        Under India&rsquo;s Digital Personal Data Protection Act, you can request a copy of your data or ask us to delete
        your account. We respond by the due date shown on your request.
      </p>

      <div className="flex flex-col gap-3 sm:flex-row">
        <button
          type="button"
          onClick={() => handleRequest("export")}
          disabled={isSubmitting !== null || hasPending("export")}
          className="flex-1 rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent disabled:cursor-not-allowed disabled:opacity-40"
        >
          {isSubmitting === "export" ? "Submitting…" : hasPending("export") ? "Export request pending" : "Request data export"}
        </button>
        <button
          type="button"
          onClick={() => handleRequest("deletion")}
          disabled={isSubmitting !== null || hasPending("deletion")}
          className="flex-1 rounded-md border border-danger px-4 py-2 text-sm font-medium text-danger disabled:cursor-not-allowed disabled:opacity-40"
        >
          {isSubmitting === "deletion" ? "Submitting…" : hasPending("deletion") ? "Deletion request pending" : "Request account deletion"}
        </button>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}

      <div className="flex flex-col gap-2">
        <h2 className="text-sm font-medium text-ink">Your requests</h2>
        {requests === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
        {requests?.length === 0 && <p className="text-sm text-ink-soft">No requests filed yet.</p>}
        <ul className="flex flex-col gap-2">
          {requests?.map((r) => (
            <RequestRow key={r.id} request={r} onChanged={load} />
          ))}
        </ul>
      </div>
    </div>
  );
}

function RequestRow({ request: r, onChanged }: { request: DataRequest; onChanged: () => Promise<void> }) {
  const [busy, setBusy] = useState<"cancel" | "download" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleCancel() {
    setBusy("cancel");
    setError(null);
    try {
      await cancelDataRequest(r.id);
      await onChanged();
    } catch (err) {
      setError(errorMessage(err, "Could not cancel this request."));
    } finally {
      setBusy(null);
    }
  }

  // A pentest pass found this download had no way back to the customer
  // it belongs to — the export only ever reached staff's own browser.
  // Opened the same way the admin side's own export button does.
  async function handleDownload() {
    setBusy("download");
    setError(null);
    try {
      const url = await downloadMyExport(r.id);
      window.open(url, "_blank");
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setError(errorMessage(err, "Could not download your data."));
    } finally {
      setBusy(null);
    }
  }

  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3 text-sm">
      <div className="flex items-center justify-between gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-ink">{TYPE_LABEL[r.type]}</span>
          <span className="text-xs text-ink-soft">
            Filed {new Date(r.requested_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })} · Due{" "}
            {new Date(r.due_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
            {r.is_overdue && r.status === "pending" ? " · Overdue" : ""}
          </span>
          {/* A pentest pass found the API already returns why a
              request was rejected (resolution_note) but this page
              never rendered it — a shopper had no way to know
              without contacting support. */}
          {r.status === "rejected" && r.resolution_note && (
            <span className="text-xs text-danger">Reason: {r.resolution_note}</span>
          )}
        </div>
        <span
          className={`shrink-0 rounded-full border px-2.5 py-1 text-xs ${
            r.status === "completed"
              ? "border-good text-good"
              : r.status === "rejected"
                ? "border-danger text-danger"
                : "border-line text-ink-soft"
          }`}
        >
          {STATUS_LABEL[r.status]}
        </span>
      </div>

      {r.status === "pending" && (
        <button
          type="button"
          onClick={handleCancel}
          disabled={busy !== null}
          className="self-start text-xs text-ink-soft underline disabled:opacity-50"
        >
          {busy === "cancel" ? "Cancelling…" : "Cancel this request"}
        </button>
      )}
      {r.status === "completed" && r.type === "export" && (
        <button
          type="button"
          onClick={handleDownload}
          disabled={busy !== null}
          className="self-start rounded-md border border-accent px-3 py-1.5 text-xs font-medium text-accent disabled:opacity-50"
        >
          {busy === "download" ? "Downloading…" : "Download my data"}
        </button>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </li>
  );
}
