"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getContactUnreadCount } from "@/lib/api/admin-cms";

/** A real count — unread Contact Us submissions (F19) — not a
 * decorative bell with an arbitrary badge number. Any staff member can
 * already read `/contact/admin` (`require_any_staff`, same "content
 * upkeep" level as the messages screen itself), so this works for the
 * whole admin, not just the owner.
 *
 * Uses the dedicated unread-count endpoint (a real COUNT query) rather
 * than fetching the message list and filtering client-side — the list
 * endpoint is now capped (a pentest pass found it had no limit at all,
 * letting an unbounded inbox flood degrade this admin), so counting from
 * a page of it would silently undercount once the inbox grows past one
 * page. */
export function NotificationBell() {
  const [unreadCount, setUnreadCount] = useState<number | null>(null);

  useEffect(() => {
    getContactUnreadCount()
      .then(setUnreadCount)
      .catch(() => setUnreadCount(null)); // silent — a notification badge is never worth an error banner
  }, []);

  return (
    <Link
      href="/admin/content/messages"
      className="relative flex h-9 w-9 items-center justify-center rounded-full border border-line text-ink-soft hover:bg-bg"
      aria-label={unreadCount ? `${unreadCount} unread contact messages` : "Contact messages"}
    >
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
        <path d="M13.73 21a2 2 0 0 1-3.46 0" />
      </svg>
      {!!unreadCount && (
        <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-danger px-1 text-[10px] font-semibold text-accent-ink">
          {unreadCount > 9 ? "9+" : unreadCount}
        </span>
      )}
    </Link>
  );
}
