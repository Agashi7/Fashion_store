"use client";

import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { MARKETING_TEMPLATES, cancelBroadcast, createBroadcast, listBroadcasts, sendBroadcast } from "@/lib/api/admin-marketing";
import type { Broadcast, BroadcastStatus } from "@/lib/api/admin-marketing";
import { errorMessage } from "@/lib/api/error-message";
import { csvCell } from "@/lib/csv";

// Design reference: a user-provided screenshot of "Murpati", a WhatsApp
// campaign-blasting admin tool — a real match for this store's own
// Marketing module (WP20's real WhatsApp broadcast messaging), unlike
// most references this run. One real, disclosed gap: the screenshot's
// Delivered/Delivery Rate/Open Rate depend on real WhatsApp delivery +
// read-receipt tracking this backend has never had (WhatsAppLog only
// ever records queued/sent/failed at send-attempt time — there's no
// webhook handling for Meta's delivered/read status callbacks, and
// building that is a real integration project, not a redesign). Per the
// user's own choice, this rebuilds the second KPI row and the table's
// completion column around a real metric instead: `target_count`, the
// actual recipient count a send targeted (captured the moment sending
// begins — see marketing/service.py::execute_broadcast_send), against
// which `sent_count` gives a genuine completion rate.
const STATUS_LABEL: Record<BroadcastStatus, string> = {
  draft: "Draft",
  scheduled: "Scheduled",
  sending: "Sending",
  sent: "Sent",
  failed: "Failed",
  cancelled: "Cancelled",
};
const STATUS_STYLE: Record<BroadcastStatus, string> = {
  draft: "border border-line text-ink-soft",
  scheduled: "bg-accent/10 text-accent",
  sending: "bg-warn-soft text-warn",
  sent: "bg-good-soft text-good",
  failed: "bg-danger/10 text-danger",
  cancelled: "border border-line text-ink-soft",
};
const STATUS_FILTER_OPTIONS: (BroadcastStatus | "all")[] = ["all", "draft", "scheduled", "sending", "sent", "failed", "cancelled"];
const TIME_FILTER_OPTIONS = [
  { value: "all", label: "All Time" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last 90 days" },
] as const;
const PAGE_SIZE = 8;

function templateLabel(templateName: string): string {
  return MARKETING_TEMPLATES.find((t) => t.value === templateName)?.label ?? templateName;
}
// Owner-only on the backend (require_owner) — a broadcast reaches every
// opted-in customer's WhatsApp at once and can't be recalled once sent.
export default function MarketingPage() {
  const [broadcasts, setBroadcasts] = useState<Broadcast[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [template, setTemplate] = useState(MARKETING_TEMPLATES[0].value);
  const [scheduledAt, setScheduledAt] = useState("");
  const [isSaving, setIsSaving] = useState(false);
  const [sendingId, setSendingId] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState<BroadcastStatus | "all">("all");
  const [timeFilter, setTimeFilter] = useState<(typeof TIME_FILTER_OPTIONS)[number]["value"]>("all");
  const [page, setPage] = useState(0);
  // The "Last N days" cutoff is measured against — captured once per
  // real fetch rather than called as Date.now() inside a render-time
  // useMemo (react-hooks/purity rejects an impure call there).
  const [fetchedAt, setFetchedAt] = useState<number | null>(null);

  useEffect(() => {
    listBroadcasts()
      .then((rows) => {
        setBroadcasts(rows);
        setFetchedAt(Date.now());
      })
      .catch((err) => setError(errorMessage(err, "Could not load broadcasts — you may not have permission.")));
  }, []);

  const kpis = useMemo(() => {
    if (!broadcasts) return null;
    const dispatched = broadcasts.filter((b) => b.target_count != null);
    const totalTargeted = dispatched.reduce((sum, b) => sum + (b.target_count ?? 0), 0);
    const totalSent = broadcasts.reduce((sum, b) => sum + b.sent_count, 0);
    return {
      total: broadcasts.length,
      completed: broadcasts.filter((b) => b.status === "sent").length,
      inProgress: broadcasts.filter((b) => b.status === "sending").length,
      scheduled: broadcasts.filter((b) => b.status === "scheduled").length,
      failed: broadcasts.filter((b) => b.status === "failed").length,
      totalSent,
      totalTargeted,
      completionRate: totalTargeted > 0 ? (totalSent / totalTargeted) * 100 : null,
    };
  }, [broadcasts]);

  const rows = useMemo(() => {
    if (!broadcasts || fetchedAt == null) return null;
    let filtered = statusFilter === "all" ? broadcasts : broadcasts.filter((b) => b.status === statusFilter);
    if (timeFilter !== "all") {
      const cutoff = fetchedAt - Number(timeFilter) * 24 * 60 * 60 * 1000;
      filtered = filtered.filter((b) => new Date(b.created_at).getTime() >= cutoff);
    }
    const q = search.trim().toLowerCase();
    if (q) filtered = filtered.filter((b) => templateLabel(b.message_template).toLowerCase().includes(q));
    return filtered;
  }, [broadcasts, fetchedAt, statusFilter, timeFilter, search]);

  const pageSignature = `${statusFilter}|${timeFilter}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  async function handleRefresh() {
    setError(null);
    try {
      setBroadcasts(await listBroadcasts());
      setFetchedAt(Date.now());
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  async function handleCreate() {
    setIsSaving(true);
    setError(null);
    try {
      const created = await createBroadcast({
        message_template: template,
        target_segment: "all_opted_in",
        scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
      });
      setBroadcasts((prev) => (prev ? [created, ...prev] : [created]));
      setScheduledAt("");
      setIsCreating(false);
    } catch (err) {
      setError(errorMessage(err, "Could not create this campaign."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleSend(broadcast: Broadcast) {
    setSendingId(broadcast.id);
    setError(null);
    try {
      const updated = await sendBroadcast(broadcast.id);
      setBroadcasts((prev) => prev?.map((b) => (b.id === updated.id ? updated : b)) ?? prev);
    } catch (err) {
      setError(errorMessage(err, "Could not send this campaign."));
    } finally {
      setSendingId(null);
    }
  }

  async function handleCancel(broadcast: Broadcast) {
    setSendingId(broadcast.id);
    setError(null);
    try {
      const updated = await cancelBroadcast(broadcast.id);
      setBroadcasts((prev) => prev?.map((b) => (b.id === updated.id ? updated : b)) ?? prev);
    } catch (err) {
      setError(errorMessage(err, "Could not cancel this campaign."));
    } finally {
      setSendingId(null);
    }
  }

  // Exports whatever's currently filtered/searched — the same real rows
  // the table shows, not just this page. No backend export endpoint
  // exists for broadcasts, same client-side pattern as every other
  // redesigned admin list page this run.
  function handleExport() {
    if (!rows || rows.length === 0) return;
    const header = ["Campaign", "Target Segment", "Status", "Targeted", "Sent", "Completion %", "Scheduled At", "Created At"];
    const csvRows = rows.map((b) => [
      templateLabel(b.message_template),
      b.target_segment,
      b.status,
      b.target_count != null ? String(b.target_count) : "",
      String(b.sent_count),
      b.target_count ? ((b.sent_count / b.target_count) * 100).toFixed(1) : "",
      b.scheduled_at ?? "",
      b.created_at,
    ]);
    const csv = [header, ...csvRows].map((row) => row.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `campaigns-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Marketing"
    // for this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={handleRefresh} className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent">
          Refresh
        </button>
        <button
          type="button"
          onClick={handleExport}
          disabled={!rows || rows.length === 0}
          className="rounded-md border border-line px-3 py-1.5 text-sm text-ink hover:border-accent disabled:opacity-40"
        >
          Export Report
        </button>
        <button type="button" onClick={() => setIsCreating((v) => !v)} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink">
          {isCreating ? "Cancel" : "Start Campaign"}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total Campaigns" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Completed" value={kpis ? String(kpis.completed) : "…"} />
        <StatCard label="In Progress" value={kpis ? String(kpis.inProgress) : "…"} />
        <StatCard label="Scheduled" value={kpis ? String(kpis.scheduled) : "…"} />
      </div>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total Sent" value={kpis ? String(kpis.totalSent) : "…"} />
        <StatCard label="Total Targeted" value={kpis ? String(kpis.totalTargeted) : "…"} />
        <StatCard label="Send Completion" value={kpis ? (kpis.completionRate != null ? `${kpis.completionRate.toFixed(1)}%` : "—") : "…"} />
        <StatCard label="Failed" value={kpis ? String(kpis.failed) : "…"} />
      </div>

      {isCreating && (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          {/* Creating a campaign only ever drafts it — sending is a
              separate, deliberate "Send now" action below, same real
              two-step safety property marketing/service.py documents:
              a broadcast reaches every opted-in customer at once and
              can't be recalled, so one accidental click can't send it. */}
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Message template
            <select value={template} onChange={(e) => setTemplate(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2">
              {MARKETING_TEMPLATES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Schedule for later (optional — leave blank to send as soon as you dispatch it)
            <input type="datetime-local" value={scheduledAt} onChange={(e) => setScheduledAt(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
          </label>
          <button type="button" onClick={handleCreate} disabled={isSaving} className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
            {isSaving ? "Creating…" : "Create draft"}
          </button>
        </div>
      )}

      <div className="rounded-lg border border-line bg-surface p-4">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search campaigns by message…"
            className="min-w-[200px] flex-1 rounded-md border border-line bg-bg px-3 py-1.5 text-sm"
          />
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as BroadcastStatus | "all")} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm">
            <option value="all">All Status</option>
            {STATUS_FILTER_OPTIONS.filter((s) => s !== "all").map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s as BroadcastStatus]}
              </option>
            ))}
          </select>
          <select value={timeFilter} onChange={(e) => setTimeFilter(e.target.value as typeof timeFilter)} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm">
            {TIME_FILTER_OPTIONS.map((t) => (
              <option key={t.value} value={t.value}>
                {t.label}
              </option>
            ))}
          </select>
        </div>

        {error && <p className="text-sm text-danger">{error}</p>}
        {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
        {rows?.length === 0 && <p className="text-sm text-ink-soft">No campaigns match this filter.</p>}

        {rows && rows.length > 0 && (
          <>
            {/* Below sm: a real table doesn't fit a phone screen without
                horizontal scrolling — a card per campaign reads better
                there. sm and up: the table, matching the reference
                screenshot. Same real data either way. */}
            <ul className="flex flex-col gap-2 sm:hidden">
              {pageRows.map((b) => (
                <CampaignCard key={b.id} broadcast={b} busy={sendingId === b.id} onSend={() => handleSend(b)} onCancel={() => handleCancel(b)} />
              ))}
            </ul>

            <div className="hidden overflow-x-auto sm:block">
              <table className="w-full min-w-[820px] text-left text-sm">
                <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                  <tr>
                    <th className="px-4 py-3 font-medium">Campaign</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Recipients</th>
                    <th className="px-4 py-3 font-medium">Completion</th>
                    <th className="px-4 py-3 font-medium">Date</th>
                    <th className="px-4 py-3 font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {pageRows.map((b) => (
                    <tr key={b.id} className="border-b border-line last:border-0">
                      <td className="px-4 py-3">
                        <div className="flex flex-col">
                          <span className="text-ink">{templateLabel(b.message_template)}</span>
                          <span className="text-xs text-ink-soft">All opted-in customers</span>
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[b.status]}`}>{STATUS_LABEL[b.status]}</span>
                      </td>
                      <td className="px-4 py-3 text-ink-soft">
                        {b.target_count != null ? `${b.target_count} targeted` : "Not yet sent"}
                        <div className="text-xs">Sent: {b.sent_count}</div>
                      </td>
                      <td className="px-4 py-3">
                        <CompletionCell broadcast={b} />
                      </td>
                      <td className="px-4 py-3 text-ink-soft">
                        {new Date(b.scheduled_at ?? b.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
                      </td>
                      <td className="px-4 py-3">
                        {b.status === "draft" && (
                          <button
                            type="button"
                            onClick={() => handleSend(b)}
                            disabled={sendingId !== null}
                            className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50"
                          >
                            {sendingId === b.id ? "Sending…" : "Send now"}
                          </button>
                        )}
                        {b.status === "scheduled" && (
                          <button
                            type="button"
                            onClick={() => handleCancel(b)}
                            disabled={sendingId !== null}
                            className="rounded-md border border-line px-3 py-1.5 text-xs font-semibold text-danger disabled:opacity-50"
                          >
                            {sendingId === b.id ? "Cancelling…" : "Cancel"}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
          </>
        )}
      </div>
    </div>
  );
}

// A real completion bar — sent_count against the real target_count
// captured when sending began — in place of the reference's Open %
// (which this backend has no delivery/read-receipt data to back).
function CompletionCell({ broadcast }: { broadcast: Broadcast }) {
  if (broadcast.target_count == null) return <span className="text-xs text-ink-soft">—</span>;
  const pct = broadcast.target_count > 0 ? Math.min(100, (broadcast.sent_count / broadcast.target_count) * 100) : 100;
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs text-ink-soft">{pct.toFixed(0)}%</span>
    </div>
  );
}

function CampaignCard({
  broadcast,
  busy,
  onSend,
  onCancel,
}: {
  broadcast: Broadcast;
  busy: boolean;
  onSend: () => void;
  onCancel: () => void;
}) {
  return (
    <li className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <span className="text-ink">{templateLabel(broadcast.message_template)}</span>
        <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[broadcast.status]}`}>{STATUS_LABEL[broadcast.status]}</span>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-xs text-ink-soft">
        <span>All opted-in customers</span>
        <span>{broadcast.target_count != null ? `${broadcast.target_count} targeted · ${broadcast.sent_count} sent` : "Not yet sent"}</span>
        <span>{new Date(broadcast.scheduled_at ?? broadcast.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}</span>
      </div>
      {broadcast.status === "draft" && (
        <button
          type="button"
          onClick={onSend}
          disabled={busy}
          className="self-start rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50"
        >
          {busy ? "Sending…" : "Send now"}
        </button>
      )}
      {broadcast.status === "scheduled" && (
        <button
          type="button"
          onClick={onCancel}
          disabled={busy}
          className="self-start rounded-md border border-line px-3 py-1.5 text-xs font-semibold text-danger disabled:opacity-50"
        >
          {busy ? "Cancelling…" : "Cancel"}
        </button>
      )}
    </li>
  );
}
