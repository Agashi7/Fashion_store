"use client";

import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { NotificationBell } from "@/components/admin/NotificationBell";
import { StaffAvatar } from "@/components/admin/StaffAvatar";
import { ThemeToggle } from "@/components/admin/ThemeToggle";
import type { Staff } from "@/lib/api/staff";
import { getPageTitle, getSearchTarget } from "@/lib/admin/nav";

/** The search follows the page: on Orders it searches orders, on Customers
 * customers, on the catalogue products — the placeholder says which — and
 * anywhere else it searches orders. It hands the text to that list page as
 * `?q=`, which the page applies to its own filter. */
export function AdminTopBar({ staff, onOpenMenu }: { staff: Staff | null; onOpenMenu: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const title = getPageTitle(pathname);
  const target = getSearchTarget(pathname);
  const [query, setQuery] = useState("");

  function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = query.trim();
    if (!q) return;
    router.push(`${target.href}?q=${encodeURIComponent(q)}`);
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

      <form onSubmit={handleSearch} className="order-last flex basis-full items-center sm:order-none sm:ml-auto sm:min-w-[180px] sm:max-w-sm sm:flex-1 sm:basis-auto">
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
            type="search"
            aria-label={target.placeholder.replace("…", "")}
            placeholder={target.placeholder}
            className="w-full rounded-full border border-line bg-bg py-2 pl-9 pr-3 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none [&::-webkit-search-cancel-button]:appearance-none"
          />
        </div>
      </form>

      <div className="ml-auto flex items-center gap-3 sm:ml-0">
        <NotificationBell />
        <ThemeToggle />
        <StaffAvatar name={staff?.name} size={32} />
      </div>
    </header>
  );
}
