"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

/** The Content section's 3 real sibling pages (Banners/Policy Pages/
 * Contact Messages) — replaces each page's own ad hoc "← Banners" /
 * "Contact messages →" text links with one shared tab row, matching
 * the tab convention used elsewhere in this admin (Reports' Sales/
 * Returns, Coupons' status filter). */
const TABS = [
  { href: "/admin/content", label: "Banners" },
  { href: "/admin/content/pages", label: "Policy Pages" },
  { href: "/admin/content/messages", label: "Contact Messages" },
];

export function ContentSubNav() {
  const pathname = usePathname();
  return (
    <div className="flex flex-wrap gap-1 rounded-md border border-line bg-surface p-1">
      {TABS.map((tab) => {
        const active = tab.href === "/admin/content" ? pathname === tab.href : pathname.startsWith(tab.href);
        return (
          <Link
            key={tab.href}
            href={tab.href}
            className={`rounded px-3 py-1.5 text-xs font-medium ${active ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"}`}
          >
            {tab.label}
          </Link>
        );
      })}
    </div>
  );
}
