"use client";

import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { NotificationBell } from "@/components/admin/NotificationBell";
import { StaffAvatar } from "@/components/admin/StaffAvatar";
import { ThemeToggle } from "@/components/admin/ThemeToggle";
import type { Staff } from "@/lib/api/staff";
import { getPageTitle } from "@/lib/admin/nav";

/** The design's "Search data, users, or reports" is a template
 * placeholder with nothing behind it — this app has no cross-entity
 * search. Wired to the one real, closely-related search that exists
 * instead: the Customers list's own `search` param. */
export function AdminTopBar({ staff, onOpenMenu }: { staff: Staff | null; onOpenMenu: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const title = getPageTitle(pathname);
  const [query, setQuery] = useState("");

  function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    router.push(`/admin/customers?search=${encodeURIComponent(query.trim())}`);
  }

  return (
    <header className="flex flex-wrap items-center gap-4 border-b border-line bg-surface px-4 py-3.5 sm:px-6">
      <button
        type="button"
        onClick={onOpenMenu}
        aria-label="Open menu"
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-ink-soft hover:bg-bg lg:hidden"
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <line x1="3" y1="6" x2="21" y2="6" /><line x1="3" y1="12" x2="21" y2="12" /><line x1="3" y1="18" x2="21" y2="18" />
        </svg>
      </button>
      <h1 className="text-lg font-semibold text-ink">{title}</h1>

      <form onSubmit={handleSearch} className="ml-auto flex min-w-[180px] max-w-sm flex-1 items-center">
        <div className="relative w-full">
          <svg
            className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-ink-soft"
            width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
          >
            <circle cx="11" cy="11" r="7" /><line x1="21" y1="21" x2="16.65" y2="16.65" />
          </svg>
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search customers…"
            className="w-full rounded-full border border-line bg-bg py-2 pl-9 pr-3 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
          />
        </div>
      </form>

      <div className="flex items-center gap-3">
        <NotificationBell />
        <ThemeToggle />
        <StaffAvatar name={staff?.name} size={32} />
      </div>
    </header>
  );
}
