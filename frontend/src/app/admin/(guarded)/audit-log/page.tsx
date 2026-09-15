"use client";

import { useEffect, useState } from "react";
import { listAuditLog } from "@/lib/api/admin-audit";
import type { AuditLogEntry } from "@/lib/api/admin-audit";
import { listStaff } from "@/lib/api/staff";
import { errorMessage } from "@/lib/api/error-message";

const PAGE_SIZE = 50;

function formatJson(raw: string | null): string | null {
  if (!raw) return null;
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw; // not JSON for some reason — show it verbatim rather than hide it
  }
}

// Owner-only on the backend (require_owner) — a read-only trail of every
// staff-attributed write across the app (coupon changes, store settings,
// order status transitions, ...), each already recorded via
// record_audit(...) in the relevant service; this is just the first place
// to read it back.
export default function AuditLogPage() {
  const [entries, setEntries] = useState<AuditLogEntry[] | null>(null);
  const [staffNames, setStaffNames] = useState<Record<string, string>>({});
  const [entityType, setEntityType] = useState("");
  const [entityId, setEntityId] = useState("");
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);

  useEffect(() => {
    // Owner-only too, but a 403 here just means the name column falls
    // back to a raw staff_id — not worth failing the whole page over.
    listStaff()
      .then((staff) => setStaffNames(Object.fromEntries(staff.map((s) => [s.id, s.name]))))
      .catch(() => {});
  }, []);

  useEffect(() => {
    listAuditLog({ entityType: entityType || undefined, entityId: entityId || undefined, limit: PAGE_SIZE, offset })
      .then((data) => {
        setEntries(data);
        setError(null);
      })
      .catch((err) => setError(errorMessage(err, "Could not load the audit log — you may not have permission.")));
  }, [entityType, entityId, offset]);

  function applyFilters(nextType: string, nextId: string) {
    setEntityType(nextType);
    setEntityId(nextId);
    setOffset(0); // a new filter always restarts from the newest entries
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Audit log" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">

      <div className="flex flex-wrap items-end gap-3">
        <label className="flex flex-col gap-1 text-xs text-ink-soft">
          Entity type
          <input
            value={entityType}
            onChange={(e) => applyFilters(e.target.value, entityId)}
            placeholder="e.g. coupon, store_settings, order"
            className="w-48 rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-soft">
          Entity ID
          <input
            value={entityId}
            onChange={(e) => applyFilters(entityType, e.target.value)}
            placeholder="exact ID"
            className="w-64 rounded-md border border-line bg-surface px-2 py-1.5 text-sm font-mono"
          />
        </label>
        {(entityType || entityId) && (
          <button type="button" onClick={() => applyFilters("", "")} className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft">
            Clear filters
          </button>
        )}
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {entries === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {entries?.length === 0 && <p className="text-sm text-ink-soft">No matching entries.</p>}

      <ul className="flex flex-col gap-2">
        {entries?.map((entry) => {
          const before = formatJson(entry.before_value_json);
          const after = formatJson(entry.after_value_json);
          const isExpanded = expandedId === entry.id;
          return (
            <li key={entry.id} className="rounded-lg border border-line bg-surface text-sm">
              <button
                type="button"
                onClick={() => setExpandedId(isExpanded ? null : entry.id)}
                disabled={!before && !after}
                className="flex w-full flex-wrap items-center justify-between gap-2 p-3 text-left disabled:cursor-default"
              >
                <div className="flex flex-col gap-0.5">
                  <span className="text-ink">
                    <span className="font-medium">{staffNames[entry.staff_id] ?? entry.staff_id}</span> — {entry.action}
                  </span>
                  <span className="text-xs text-ink-soft">
                    {entry.entity_type} · <span className="font-mono">{entry.entity_id}</span>
                  </span>
                </div>
                <span className="text-xs text-ink-soft">
                  {new Date(entry.created_at).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })}
                  {(before || after) && <span className="ml-2">{isExpanded ? "▲" : "▼"}</span>}
                </span>
              </button>
              {isExpanded && (before || after) && (
                <div className="grid grid-cols-1 gap-3 border-t border-line p-3 sm:grid-cols-2">
                  <div>
                    <p className="mb-1 text-xs font-medium text-ink-soft">Before</p>
                    <pre className="overflow-x-auto rounded-md bg-bg p-2 text-xs text-ink-soft">{before ?? "—"}</pre>
                  </div>
                  <div>
                    <p className="mb-1 text-xs font-medium text-ink-soft">After</p>
                    <pre className="overflow-x-auto rounded-md bg-bg p-2 text-xs text-ink">{after ?? "—"}</pre>
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>

      <div className="flex items-center gap-3">
        <button type="button" onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))} disabled={offset === 0} className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft disabled:opacity-50">
          ← Newer
        </button>
        <button
          type="button"
          onClick={() => setOffset(offset + PAGE_SIZE)}
          disabled={!entries || entries.length < PAGE_SIZE}
          className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft disabled:opacity-50"
        >
          Older →
        </button>
      </div>
    </div>
  );
}
