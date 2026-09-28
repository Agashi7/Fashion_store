"use client";

import { useEffect, useState } from "react";
import { ContentSubNav } from "@/components/admin/ContentSubNav";
import { deleteContactMessage, getContactUnreadCount, listContactMessagesAdmin, setContactMessageRead } from "@/lib/api/admin-cms";
import type { ContactMessage } from "@/lib/api/admin-cms";
import { errorMessage } from "@/lib/api/error-message";

const PAGE_SIZE = 50;

// A pentest pass found this page fetching every contact message ever
// submitted with no limit at all — combined with the rate-limit bypass
// fixed alongside it (an attacker could flood this inbox by rotating the
// sender email on each submission), that made this page's own load
// unbounded too. Real offset paging here instead of a client-side slice
// of "everything" — there's no cheap total count to drive the shared
// Pagination component's page-number row, so this is a plain
// previous/next control over the same limit/offset the backend now
// enforces.
export default function ContactMessagesPage() {
  const [messages, setMessages] = useState<ContactMessage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [unreadCount, setUnreadCount] = useState(0);

  async function load(targetPage: number) {
    const [rows, unread] = await Promise.all([
      listContactMessagesAdmin(PAGE_SIZE, targetPage * PAGE_SIZE),
      getContactUnreadCount(),
    ]);
    setMessages(rows);
    setHasMore(rows.length === PAGE_SIZE);
    setUnreadCount(unread);
  }

  // Direct .then()/.catch() chain, not a call to `load()` — eslint's
  // react-hooks/set-state-in-effect flags calling any function that
  // (even indirectly) sets state from inside an effect body, regardless
  // of it being async; see the Logistics/Returns pages for the same
  // pattern. `load()` stays for reuse from the row actions below.
  useEffect(() => {
    Promise.all([listContactMessagesAdmin(PAGE_SIZE, page * PAGE_SIZE), getContactUnreadCount()])
      .then(([rows, unread]) => {
        setMessages(rows);
        setHasMore(rows.length === PAGE_SIZE);
        setUnreadCount(unread);
      })
      .catch((err) => setError(errorMessage(err)));
  }, [page]);

  async function handleToggleRead(message: ContactMessage) {
    setBusyId(message.id);
    try {
      await setContactMessageRead(message.id, !message.is_read);
      await load(page);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(message: ContactMessage) {
    setBusyId(message.id);
    try {
      await deleteContactMessage(message.id);
      await load(page);
    } catch (err) {
      setError(errorMessage(err, "Could not delete this message."));
    } finally {
      setBusyId(null);
    }
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Content" for
    // this route and its siblings (lib/admin/nav.ts's getPageTitle).
    <div className="flex max-w-2xl flex-col gap-4">
      <ContentSubNav />

      {unreadCount > 0 && (
        <span className="self-start rounded-full bg-accent/10 px-2.5 py-1 text-xs font-medium text-accent">{unreadCount} unread</span>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {messages === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {messages?.length === 0 && <p className="text-sm text-ink-soft">No messages yet — the storefront&apos;s Contact page submits here.</p>}

      <ul className="flex flex-col gap-3">
        {messages?.map((message) => (
          <li
            key={message.id}
            className={`flex flex-col gap-2 rounded-lg border p-4 text-sm ${
              message.is_read ? "border-line bg-surface" : "border-accent bg-accent/5"
            }`}
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="flex flex-col gap-0.5">
                <span className="font-medium text-ink">{message.name}</span>
                <span className="text-xs text-ink-soft">
                  {message.email}
                  {message.phone ? ` · ${message.phone}` : ""} ·{" "}
                  {new Date(message.created_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleToggleRead(message)}
                  disabled={busyId === message.id}
                  className={`rounded-full px-2.5 py-1 text-xs ${message.is_read ? "bg-bg text-ink-soft" : "bg-accent/20 text-accent"}`}
                >
                  {message.is_read ? "Mark unread" : "Mark read"}
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(message)}
                  disabled={busyId === message.id}
                  className="text-xs text-danger underline"
                >
                  Delete
                </button>
              </div>
            </div>
            <p className="whitespace-pre-line text-ink-soft">{message.message}</p>
          </li>
        ))}
      </ul>

      {messages && (messages.length > 0 || page > 0) && (
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            disabled={page === 0}
            className="rounded-md border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-40"
          >
            ← Previous
          </button>
          <span className="text-xs text-ink-soft">Page {page + 1}</span>
          <button
            type="button"
            onClick={() => setPage((p) => p + 1)}
            disabled={!hasMore}
            className="rounded-md border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-40"
          >
            Next →
          </button>
        </div>
      )}
    </div>
  );
}
