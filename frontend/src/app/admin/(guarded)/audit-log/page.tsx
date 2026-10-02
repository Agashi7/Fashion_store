"use client";

import { Fragment, useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { getAuditLogFacets, getAuditLogStats, listAuditLog } from "@/lib/api/admin-audit";
import type { AuditLogEntry, AuditLogFacets, AuditLogStats } from "@/lib/api/admin-audit";
import { listStaff } from "@/lib/api/staff";
import type { Staff } from "@/lib/api/staff";
import { errorMessage } from "@/lib/api/error-message";
import { csvCell } from "@/lib/csv";
import { formatDateTime } from "@/lib/format";

const PAGE_SIZE = 15;
// The list endpoint caps a single request at 200 rows (le=200) — the
// one genuinely unbounded list in the admin app (every write, forever,
// across every module). A pentest pass found this cap had no way past
// it at all beyond narrowing with entity-type/action; staff/date
// filters (above) now narrow the search itself, and "Load older
// entries" (below) pages further back with the same filters applied,
// so this is a per-request batch size, not a hard ceiling on the page.
const FETCH_LIMIT = 200;

type Operation = "Create" | "Update" | "Delete" | "Other";

function operationOf(action: string): Operation {
  if (action.endsWith(".create")) return "Create";
  if (action.endsWith(".update")) return "Update";
  if (action.endsWith(".delete")) return "Delete";
  return "Other"; // most of this trail — review.moderate, wallet.adjust, order.status_update, ... — isn't create/update/delete shaped
}

const OPERATION_STYLE: Record<Operation, string> = {
  Create: "bg-good-soft text-good",
  Update: "bg-warn-soft text-warn",
  Delete: "bg-danger/10 text-danger",
  Other: "bg-line/40 text-ink-soft",
};

function parseJsonSafe(raw: string | null): Record<string, unknown> | null {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    return typeof parsed === "object" && parsed !== null ? (parsed as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function formatJson(raw: string | null): string | null {
  if (!raw) return null;
  try {
    return JSON.stringify(JSON.parse(raw), null, 2);
  } catch {
    return raw; // not JSON for some reason — show it verbatim rather than hide it
  }
}

// AuditLog stores only entity_type + a raw entity_id, no generic
// display-name field, and building id→name lookups for the dozen-plus
// entity types this trail spans (coupon, order, product, banner,
// cms_page, staff, review, return, broadcast, store_settings,
// pincode, ...) would be a large, brittle undertaking for one view.
// Instead: read the row's own real before/after JSON snapshot — data
// the write itself already recorded — for a familiar display field,
// falling back to the raw ID rather than inventing one.
const LABEL_KEYS = ["name", "title", "code", "slug"] as const;
function resourceLabel(entry: AuditLogEntry): string {
  for (const raw of [entry.after_value_json, entry.before_value_json]) {
    const obj = parseJsonSafe(raw);
    if (!obj) continue;
    for (const key of LABEL_KEYS) {
      const value = obj[key];
      if (typeof value === "string" && value.trim()) return value;
    }
  }
  return entry.entity_id;
}

// Raw codes ("staff.login_success", "cms_page") read like log output; the
// table shows them as words (F83). Filters still send the raw values.
const ENTITY_LABELS: Record<string, string> = { cms_page: "Policy page", store_settings: "Store settings", cod_remittance: "COD remittance" };
function humanize(code: string): string {
  const words = code.replace(/[._]/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
function entityLabel(entityType: string): string {
  return ENTITY_LABELS[entityType] ?? humanize(entityType);
}
/** "staff.login_success" → "Login success" (the entity is its own column). */
function actionLabel(action: string): string {
  const dot = action.indexOf(".");
  return humanize(dot >= 0 ? action.slice(dot + 1) : action);
}
function shortId(id: string): string {
  return `#${id.slice(0, 8).toUpperCase()}`;
}

// Owner-only on the backend (require_owner) — a read-only trail of
// every staff-attributed write across the admin app (coupon changes,
// store settings, order status transitions, banner/CMS edits, COD
// remittances, returns, reviews, broadcasts, DPDP requests, ...), each
// already recorded via record_audit(...) in the relevant service.
export default function AuditLogPage() {
  const [entries, setEntries] = useState<AuditLogEntry[] | null>(null);
  const [stats, setStats] = useState<AuditLogStats | null>(null);
  const [facets, setFacets] = useState<AuditLogFacets | null>(null);
  const [staffList, setStaffList] = useState<Staff[]>([]);
  const [staffNames, setStaffNames] = useState<Record<string, string>>({});
  const [search, setSearch] = useState("");
  const [entityTypeFilter, setEntityTypeFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  // A pentest pass found no way to narrow an investigation to one staff
  // member or a date range — an owner searching for what someone did
  // last month had nothing but the 200-row fetch cap to eyeball.
  const [staffFilter, setStaffFilter] = useState("");
  const [dateFromFilter, setDateFromFilter] = useState("");
  const [dateToFilter, setDateToFilter] = useState("");
  const [page, setPage] = useState(0);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Whether the most recent fetch returned a full batch — if so, there
  // may be older matching rows beyond what's currently loaded.
  const [hasMore, setHasMore] = useState(false);
  const [isLoadingMore, setIsLoadingMore] = useState(false);

  useEffect(() => {
    // Owner-only too, but a 403 here just means the name column falls
    // back to a raw staff_id — not worth failing the whole page over.
    listStaff()
      .then((staff) => {
        setStaffList(staff);
        setStaffNames(Object.fromEntries(staff.map((s) => [s.id, s.name])));
      })
      .catch(() => {});
    getAuditLogStats().then(setStats).catch(() => {});
    getAuditLogFacets().then(setFacets).catch(() => {});
  }, []);

  // entityTypeFilter/actionFilter/staffFilter/date filters are real
  // server-side filters (a fresh fetch on change, replacing whatever
  // was loaded before — including anything pulled in via "Load older
  // entries" below); search is client-side over the fetched batch.
  useEffect(() => {
    listAuditLog({
      entityType: entityTypeFilter || undefined, action: actionFilter || undefined,
      staffId: staffFilter || undefined, dateFrom: dateFromFilter || undefined, dateTo: dateToFilter || undefined,
      limit: FETCH_LIMIT, offset: 0,
    })
      .then((data) => {
        setEntries(data);
        setHasMore(data.length === FETCH_LIMIT);
        setError(null);
      })
      .catch((err) => setError(errorMessage(err, "Could not load the audit log — you may not have permission.")));
  }, [entityTypeFilter, actionFilter, staffFilter, dateFromFilter, dateToFilter]);

  // A pentest pass found this trail had no way to reach anything past
  // the first 200 matching rows at all — narrowing with a filter above
  // usually brings the real target range well under that cap, but for
  // a broad, long-lived investigation this pages further back on demand
  // rather than silently stopping.
  async function handleLoadMore() {
    if (!entries) return;
    setIsLoadingMore(true);
    try {
      const more = await listAuditLog({
        entityType: entityTypeFilter || undefined, action: actionFilter || undefined,
        staffId: staffFilter || undefined, dateFrom: dateFromFilter || undefined, dateTo: dateToFilter || undefined,
        limit: FETCH_LIMIT, offset: entries.length,
      });
      setEntries([...entries, ...more]);
      setHasMore(more.length === FETCH_LIMIT);
    } catch (err) {
      setError(errorMessage(err, "Could not load older entries."));
    } finally {
      setIsLoadingMore(false);
    }
  }

  const rows = useMemo(() => {
    if (!entries) return null;
    const q = search.trim().toLowerCase();
    if (!q) return entries;
    return entries.filter((entry) => {
      const staffName = staffNames[entry.staff_id] ?? entry.staff_id;
      return (
        staffName.toLowerCase().includes(q) ||
        entry.action.toLowerCase().includes(q) ||
        entry.entity_type.toLowerCase().includes(q) ||
        entry.entity_id.toLowerCase().includes(q) ||
        resourceLabel(entry).toLowerCase().includes(q)
      );
    });
  }, [entries, search, staffNames]);

  // A new filter/search invalidates the current page — adjusted here,
  // at render time (same pattern as the Customers page's own
  // search-reset).
  const pageSignature = `${entityTypeFilter}|${actionFilter}|${staffFilter}|${dateFromFilter}|${dateToFilter}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  // Exports every row currently matching the active filters/search
  // (not just this page) — same client-side pattern as Reviews/Orders;
  // no backend export endpoint exists for the audit trail.
  function handleExport() {
    if (!rows || rows.length === 0) return;
    const header = ["Time", "Staff", "Action", "Resource Type", "Resource", "Entity ID"];
    const csvRows = rows.map((entry) => [
      new Date(entry.created_at).toISOString(),
      staffNames[entry.staff_id] ?? entry.staff_id,
      entry.action,
      entry.entity_type,
      resourceLabel(entry),
      entry.entity_id,
    ]);
    const csv = [header, ...csvRows].map((row) => row.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `audit-log-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Audit log"
    // for this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total logs" value={stats ? String(stats.total_logs) : "…"} />
        <StatCard label="Today's logs" value={stats ? String(stats.today_logs) : "…"} />
        {/* No "Failed Operations" — record_audit() only ever runs after
            its mutation already succeeded (RBAC-3: the audit row and
            the mutation commit or roll back together), so a failed
            write is never logged and that number would be a permanent,
            uninformative 0. Delete-count is the real "risk to watch"
            figure in its place. */}
        <StatCard label="Delete operations" value={stats ? String(stats.delete_operations) : "…"} />
        <StatCard label="Active users (7d)" value={stats ? String(stats.active_users_7d) : "…"} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by staff, action, or resource…"
            className="w-72 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
          />
          <select
            value={entityTypeFilter}
            onChange={(e) => setEntityTypeFilter(e.target.value)}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
          >
            <option value="">All resource types</option>
            {facets?.entity_types.map((t) => (
              <option key={t} value={t}>
                {entityLabel(t)}
              </option>
            ))}
          </select>
          <select
            value={actionFilter}
            onChange={(e) => setActionFilter(e.target.value)}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
          >
            <option value="">All actions</option>
            {facets?.actions.map((a) => (
              <option key={a} value={a}>
                {a.includes(".") ? `${entityLabel(a.slice(0, a.indexOf(".")))}: ${actionLabel(a).toLowerCase()}` : actionLabel(a)}
              </option>
            ))}
          </select>
          <select
            value={staffFilter}
            onChange={(e) => setStaffFilter(e.target.value)}
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm"
          >
            <option value="">All staff</option>
            {staffList.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <input
            type="date"
            value={dateFromFilter}
            onChange={(e) => setDateFromFilter(e.target.value)}
            aria-label="From date"
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink-soft"
          />
          <input
            type="date"
            value={dateToFilter}
            onChange={(e) => setDateToFilter(e.target.value)}
            aria-label="To date"
            className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink-soft"
          />
        </div>
        <button
          type="button"
          onClick={handleExport}
          disabled={!rows || rows.length === 0}
          className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft disabled:opacity-50"
        >
          Export CSV
        </button>
      </div>

      {hasMore && (
        <p className="flex flex-wrap items-center gap-2 text-xs text-ink-soft">
          Showing {entries?.length ?? 0} matching records — there may be more.
          <button
            type="button"
            onClick={handleLoadMore}
            disabled={isLoadingMore}
            className="rounded-md border border-line px-2 py-1 text-xs text-ink disabled:opacity-50"
          >
            {isLoadingMore ? "Loading…" : "Load older entries"}
          </button>
        </p>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No matching entries.</p>}

      {rows && rows.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a real table doesn't fit a phone screen without
              horizontal scrolling — a card per entry reads better
              there. sm and up: the table, matching the reference
              screenshot. The only per-row action is expand-to-view-diff
              on both. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {pageRows.map((entry) => (
              <AuditRowCard
                key={entry.id}
                entry={entry}
                staffName={staffNames[entry.staff_id] ?? entry.staff_id}
                isExpanded={expandedId === entry.id}
                onToggle={() => setExpandedId(expandedId === entry.id ? null : entry.id)}
              />
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[880px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Time</th>
                  <th className="px-4 py-3 font-medium">Staff</th>
                  <th className="px-4 py-3 font-medium">Action</th>
                  <th className="px-4 py-3 font-medium">Resource Type</th>
                  <th className="px-4 py-3 font-medium">Resource</th>
                  <th className="w-8 px-4 py-3" />
                </tr>
              </thead>
              <tbody>
                {pageRows.map((entry) => {
                  const before = formatJson(entry.before_value_json);
                  const after = formatJson(entry.after_value_json);
                  const isExpanded = expandedId === entry.id;
                  const hasDiff = Boolean(before || after);
                  const op = operationOf(entry.action);
                  return (
                    <Fragment key={entry.id}>
                      <tr
                        onClick={() => hasDiff && setExpandedId(isExpanded ? null : entry.id)}
                        className={`border-b border-line last:border-0 ${hasDiff ? "cursor-pointer hover:bg-bg" : ""}`}
                      >
                        <td className="px-4 py-3 text-ink-soft">
                          {formatDateTime(entry.created_at)}
                        </td>
                        <td className="px-4 py-3 text-ink">{staffNames[entry.staff_id] ?? entry.staff_id}</td>
                        <td className="px-4 py-3">
                          <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${OPERATION_STYLE[op]}`}>
                            {actionLabel(entry.action)}
                          </span>
                        </td>
                        <td className="px-4 py-3 text-ink-soft">{entityLabel(entry.entity_type)}</td>
                        <td className="px-4 py-3">
                          <ResourceCell entry={entry} />
                        </td>
                        <td className="px-4 py-3 text-xs text-ink-soft">{hasDiff ? (isExpanded ? "▲" : "▼") : ""}</td>
                      </tr>
                      {isExpanded && hasDiff && (
                        <tr className="border-b border-line bg-bg last:border-0">
                          <td colSpan={6} className="p-3">
                            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                              <div>
                                <p className="mb-1 text-xs font-medium text-ink-soft">Before</p>
                                <pre className="overflow-x-auto rounded-md bg-surface p-2 text-xs text-ink-soft">{before ?? "—"}</pre>
                              </div>
                              <div>
                                <p className="mb-1 text-xs font-medium text-ink-soft">After</p>
                                <pre className="overflow-x-auto rounded-md bg-surface p-2 text-xs text-ink">{after ?? "—"}</pre>
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function AuditRowCard({
  entry,
  staffName,
  isExpanded,
  onToggle,
}: {
  entry: AuditLogEntry;
  staffName: string;
  isExpanded: boolean;
  onToggle: () => void;
}) {
  const before = formatJson(entry.before_value_json);
  const after = formatJson(entry.after_value_json);
  const hasDiff = Boolean(before || after);
  const op = operationOf(entry.action);

  return (
    <li className="rounded-lg border border-line text-sm">
      <button type="button" onClick={onToggle} disabled={!hasDiff} className="flex w-full flex-col gap-1.5 p-3 text-left disabled:cursor-default">
        <div className="flex items-center justify-between gap-2">
          <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${OPERATION_STYLE[op]}`}>{actionLabel(entry.action)}</span>
          {hasDiff && <span className="text-xs text-ink-soft">{isExpanded ? "▲" : "▼"}</span>}
        </div>
        <ResourceCell entry={entry} />
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-soft">
          <span>
            {staffName} · {entityLabel(entry.entity_type)}
          </span>
          <span>
            {formatDateTime(entry.created_at)}
          </span>
        </div>
      </button>
      {isExpanded && hasDiff && (
        <div className="grid grid-cols-1 gap-3 border-t border-line p-3">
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
}

/** A readable name when the change recorded one, with a short id beside it;
 * otherwise just the short id (the full one is in its tooltip). It used to
 * print the full 36-character id twice. */
function ResourceCell({ entry }: { entry: AuditLogEntry }) {
  const label = resourceLabel(entry);
  const named = label !== entry.entity_id;
  return (
    <div className="flex flex-col">
      {named && <span className="text-ink">{label}</span>}
      <span className="font-mono text-[11px] text-ink-soft" title={entry.entity_id}>
        {shortId(entry.entity_id)}
      </span>
    </div>
  );
}
