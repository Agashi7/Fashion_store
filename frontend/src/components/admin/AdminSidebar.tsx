"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { StaffAvatar } from "@/components/admin/StaffAvatar";
import type { Staff } from "@/lib/api/staff";
import { CATALOG_MENU, MAIN_MENU, OWNER_MENU, type NavLink } from "@/lib/admin/nav";

// One icon per real route in lib/admin/nav.ts — kept here (not in that
// file) so the shared nav data stays plain, importable from a Server
// Component-safe module with no JSX.
const ICONS: Record<string, ReactNode> = {
  "/admin": <IconGrid />,
  "/admin/orders": <IconCart />,
  "/admin/customers": <IconUser />,
  "/admin/logistics": <IconBanknote />,
  "/admin/returns": <IconRotate />,
  "/admin/catalog": <IconTag />,
  "/admin/catalog/categories": <IconList />,
  "/admin/reviews": <IconStar />,
  "/admin/content": <IconImage />,
  "/admin/coupons": <IconTicket />,
  "/admin/marketing": <IconMegaphone />,
  "/admin/compliance": <IconShield />,
  "/admin/reporting": <IconBarChart />,
  "/admin/settings": <IconSettings />,
  "/admin/audit-log": <IconClipboard />,
  "/admin/staff": <IconUsers />,
};

/** The single nav link that best matches the current path — longest
 * prefix wins, mirroring `getPageTitle`'s own rule.
 *
 * A plain per-item `startsWith` lit up two entries at once on every
 * nested route: `/admin/catalog/categories` starts with `/admin/catalog`
 * too, so Catalog and Categories were both highlighted (F37).
 */
function activeNavHref(pathname: string, links: NavLink[]): string | null {
  let best: string | null = null;
  for (const { href } of links) {
    const matches = href === "/admin" ? pathname === "/admin" : pathname.startsWith(href);
    if (matches && (best === null || href.length > best.length)) best = href;
  }
  return best;
}

export function AdminSidebar({
  staff,
  onLogout,
  mobileOpen,
  onCloseMobile,
}: {
  staff: Staff | null;
  onLogout: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const sections: NavLink[][] =
    staff?.role === "owner" ? [MAIN_MENU, CATALOG_MENU, OWNER_MENU] : [MAIN_MENU, CATALOG_MENU];
  const sectionLabels = ["Main menu", "Catalog", "Admin"];
  // Resolved across every visible section, not per item, so exactly one
  // link can ever be highlighted.
  const activeHref = activeNavHref(pathname, sections.flat());

  return (
    <>
      {/* Below `lg` the sidebar is an off-canvas drawer (fixed +
          translate), not a permanently-visible 240px column — that's
          what was actually causing the horizontal overflow on phone
          widths this component introduced in the first place. */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 bg-black/40 lg:hidden" onClick={onCloseMobile} aria-hidden="true" />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex h-screen shrink-0 flex-col border-r border-line bg-surface transition-transform lg:sticky lg:top-0 lg:translate-x-0 lg:transition-[width] ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        } ${collapsed ? "w-60 lg:w-16" : "w-60"}`}
      >
      <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-4">
        {!collapsed && (
          <Link href="/admin" className="font-serif text-lg font-semibold text-ink">
            Kovilpatti Silks
          </Link>
        )}
        <button
          type="button"
          onClick={() => setCollapsed((c) => !c)}
          aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-ink-soft hover:bg-bg"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
            <polyline points={collapsed ? "9 6 15 12 9 18" : "15 6 9 12 15 18"} />
          </svg>
        </button>
      </div>

      <nav className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 py-4">
        {sections.map((items, i) => (
          <div key={sectionLabels[i]} className="flex flex-col gap-1">
            {!collapsed && (
              <span className="px-2 pb-1 text-[11px] font-medium uppercase tracking-wide text-ink-soft">
                {sectionLabels[i]}
              </span>
            )}
            {items.map((item) => {
              const active = item.href === activeHref;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  title={collapsed ? item.label : undefined}
                  onClick={onCloseMobile}
                  className={`flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm ${
                    active ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-bg"
                  }`}
                >
                  <span className="shrink-0">{ICONS[item.href]}</span>
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      <div className="border-t border-line p-3">
        <div className={`flex items-center gap-2.5 rounded-md p-2 ${collapsed ? "justify-center" : ""}`}>
          <StaffAvatar name={staff?.name} size={32} />
          {!collapsed && (
            <div className="flex min-w-0 flex-1 flex-col">
              <span className="truncate text-sm font-medium text-ink">{staff?.name ?? "…"}</span>
              <span className="truncate text-xs capitalize text-ink-soft">{staff?.role}</span>
            </div>
          )}
          <button type="button" onClick={onLogout} aria-label="Sign out" className="shrink-0 text-ink-soft hover:text-danger">
            <IconLogout />
          </button>
        </div>
        <Link
          href="/"
          className={`mt-1 flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm text-ink-soft hover:bg-bg ${
            collapsed ? "justify-center" : ""
          }`}
          title={collapsed ? "Your Shop" : undefined}
        >
          <IconExternalLink />
          {!collapsed && "Your Shop"}
        </Link>
      </div>
      </aside>
    </>
  );
}

// Minimal inline line icons — this project has never pulled in an icon
// library (same call as WeeklyLineChart's own chart), so a dozen small
// hand-drawn SVGs beat a new dependency for this.
function IconGrid() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" />
    </svg>
  );
}
function IconCart() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="9" cy="21" r="1" /><circle cx="20" cy="21" r="1" />
      <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
    </svg>
  );
}
function IconUser() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" />
    </svg>
  );
}
function IconBanknote() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="2" y="6" width="20" height="12" rx="2" /><circle cx="12" cy="12" r="2" />
    </svg>
  );
}
function IconRotate() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M1 4v6h6" /><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10" />
    </svg>
  );
}
function IconTag() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M20.59 13.41 11 3.83A2 2 0 0 0 9.59 3.24L3 3v6.59a2 2 0 0 0 .59 1.41l9.58 9.58a2 2 0 0 0 2.82 0l4.6-4.6a2 2 0 0 0 0-2.82Z" />
      <circle cx="7.5" cy="7.5" r="1.5" fill="currentColor" stroke="none" />
    </svg>
  );
}
function IconList() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <line x1="8" y1="6" x2="21" y2="6" /><line x1="8" y1="12" x2="21" y2="12" /><line x1="8" y1="18" x2="21" y2="18" />
      <line x1="3" y1="6" x2="3.01" y2="6" /><line x1="3" y1="12" x2="3.01" y2="12" /><line x1="3" y1="18" x2="3.01" y2="18" />
    </svg>
  );
}
function IconStar() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
    </svg>
  );
}
function IconImage() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="3" y="3" width="18" height="18" rx="2" /><circle cx="8.5" cy="8.5" r="1.5" /><path d="M21 15l-5-5L5 21" />
    </svg>
  );
}
function IconTicket() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M2 9a3 3 0 1 1 0 6v3a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-3a3 3 0 1 1 0-6V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z" />
    </svg>
  );
}
function IconMegaphone() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M3 11l18-5v12L3 13v-2Z" /><path d="M11.6 16.8A3 3 0 1 1 6 15" />
    </svg>
  );
}
function IconShield() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10Z" />
    </svg>
  );
}
function IconBarChart() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <line x1="12" y1="20" x2="12" y2="10" /><line x1="18" y1="20" x2="18" y2="4" /><line x1="6" y1="20" x2="6" y2="16" />
    </svg>
  );
}
function IconSettings() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" />
    </svg>
  );
}
function IconClipboard() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <rect x="8" y="2" width="8" height="4" rx="1" /><path d="M9 4H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-3" />
    </svg>
  );
}
function IconUsers() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" />
      <path d="M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" />
    </svg>
  );
}
function IconLogout() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><polyline points="16 17 21 12 16 7" /><line x1="21" y1="12" x2="9" y2="12" />
    </svg>
  );
}
function IconExternalLink() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
      <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" /><polyline points="15 3 21 3 21 9" /><line x1="10" y1="14" x2="21" y2="3" />
    </svg>
  );
}
