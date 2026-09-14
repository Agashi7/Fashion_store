"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { deleteContactMessage, listContactMessagesAdmin, setContactMessageRead } from "@/lib/api/admin-cms";
import type { ContactMessage } from "@/lib/api/admin-cms";
import { errorMessage } from "@/lib/api/error-message";

export default function ContactMessagesPage() {
  const [messages, setMessages] = useState<ContactMessage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    setMessages(await listContactMessagesAdmin());
  }

  useEffect(() => {
    listContactMessagesAdmin()
      .then(setMessages)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleToggleRead(message: ContactMessage) {
    setBusyId(message.id);
    try {
      await setContactMessageRead(message.id, !message.is_read);
      await load();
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
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not delete this message."));
    } finally {
      setBusyId(null);
    }
  }

  const unreadCount = messages?.filter((m) => !m.is_read).length ?? 0;

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold text-ink">
          Contact messages{unreadCount > 0 && <span className="ml-2 text-sm font-normal text-accent">{unreadCount} unread</span>}
        </h1>
        <Link href="/admin/content" className="text-sm text-accent underline">
          ← Banners
        </Link>
      </div>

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
    </div>
  );
}
