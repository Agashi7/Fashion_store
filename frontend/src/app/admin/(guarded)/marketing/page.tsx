"use client";

import { useEffect, useState } from "react";
import { MARKETING_TEMPLATES, createBroadcast, listBroadcasts, sendBroadcast } from "@/lib/api/admin-marketing";
import type { Broadcast, BroadcastStatus } from "@/lib/api/admin-marketing";
import { errorMessage } from "@/lib/api/error-message";

const STATUS_STYLE: Record<BroadcastStatus, string> = {
  draft: "border border-line text-ink-soft",
  scheduled: "bg-accent/10 text-accent",
  sending: "bg-accent/10 text-accent",
  sent: "bg-good-soft text-good",
  failed: "bg-danger/10 text-danger",
};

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

  async function load() {
    setBroadcasts(await listBroadcasts());
  }

  useEffect(() => {
    listBroadcasts()
      .then(setBroadcasts)
      .catch((err) => setError(errorMessage(err, "Could not load broadcasts — you may not have permission.")));
  }, []);

  async function handleCreate() {
    setIsSaving(true);
    setError(null);
    try {
      await createBroadcast({
        message_template: template,
        target_segment: "all_opted_in",
        scheduled_at: scheduledAt ? new Date(scheduledAt).toISOString() : null,
      });
      setScheduledAt("");
      setIsCreating(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not create this broadcast."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleSend(broadcast: Broadcast) {
    setSendingId(broadcast.id);
    setError(null);
    try {
      await sendBroadcast(broadcast.id);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not send this broadcast."));
    } finally {
      setSendingId(null);
    }
  }

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Broadcasts</h1>

      {error && <p className="text-sm text-danger">{error}</p>}
      {broadcasts === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {broadcasts?.length === 0 && <p className="text-sm text-ink-soft">No broadcasts yet.</p>}

      <ul className="flex flex-col gap-3">
        {broadcasts?.map((b) => (
          <li key={b.id} className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-col gap-0.5">
                <span className="text-ink">{MARKETING_TEMPLATES.find((t) => t.value === b.message_template)?.label ?? b.message_template}</span>
                <span className="text-xs text-ink-soft">
                  All opted-in customers
                  {b.scheduled_at ? ` · scheduled for ${new Date(b.scheduled_at).toLocaleString("en-IN")}` : ""}
                </span>
              </div>
              <span className={`rounded-full px-2.5 py-1 text-xs capitalize ${STATUS_STYLE[b.status]}`}>{b.status}</span>
            </div>
            <div className="flex items-center justify-between text-xs text-ink-soft">
              <span>Sent to {b.sent_count} customer{b.sent_count === 1 ? "" : "s"}</span>
              {b.status === "draft" && (
                <button type="button" onClick={() => handleSend(b)} disabled={sendingId !== null} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
                  {sendingId === b.id ? "Sending…" : "Send now"}
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>

      {isCreating ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Template
            <select value={template} onChange={(e) => setTemplate(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2">
              {MARKETING_TEMPLATES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Send at (optional — leave blank to keep as a draft you send manually)
            <input type="datetime-local" value={scheduledAt} onChange={(e) => setScheduledAt(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
          </label>
          <div className="flex gap-2">
            <button type="button" onClick={handleCreate} disabled={isSaving} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Creating…" : "Create broadcast"}
            </button>
            <button type="button" onClick={() => setIsCreating(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsCreating(true)} className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent">
          + New broadcast
        </button>
      )}
    </div>
  );
}
