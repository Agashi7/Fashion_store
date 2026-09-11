"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { checkAuthOnMount, useIsAuthenticated } from "@/lib/auth/tokens";
import { useStaffStore } from "@/store/staff-store";

const NAV_ITEMS = [
  { href: "/admin", label: "Dashboard" },
  { href: "/admin/orders", label: "Orders" },
  { href: "/admin/catalog", label: "Catalog" },
  { href: "/admin/customers", label: "Customers" },
  { href: "/admin/logistics", label: "COD" },
  { href: "/admin/returns", label: "Returns" },
  { href: "/admin/reviews", label: "Reviews" },
  { href: "/admin/content", label: "Content" },
  { href: "/admin/coupons", label: "Coupons" },
];
const OWNER_NAV_ITEMS = [
  { href: "/admin/compliance", label: "Compliance" },
  { href: "/admin/reporting", label: "Reports" },
  { href: "/admin/marketing", label: "Marketing" },
  { href: "/admin/settings", label: "Settings" },
  { href: "/admin/audit-log", label: "Audit log" },
  { href: "/admin/staff", label: "Team" },
];

function isNavItemActive(pathname: string, href: string): boolean {
  return href === "/admin" ? pathname === "/admin" : pathname.startsWith(href);
}

// Same auth-guard shape as (shop)/account/layout.tsx, including the same
// fix for the same bug: a hard load straight into /admin/* hits
// useIsAuthenticated()'s SSR-safe "false" before its real value lands,
// so the mount check goes through checkAuthOnMount() (a direct
// localStorage read) instead of trusting that hook alone. See
// lib/auth/tokens.ts's doc comment and the F5 README notes for why.
export default function AdminLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const loggedIn = useIsAuthenticated("staff");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    checkAuthOnMount("staff", (loggedInNow) => {
      if (loggedInNow) setReady(true);
      else router.replace(`/admin/login?next=${encodeURIComponent(pathname)}`);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (ready && !loggedIn) {
      router.replace(`/admin/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [ready, loggedIn, pathname, router]);

  const staff = useStaffStore((state) => state.staff);
  const fetchMe = useStaffStore((state) => state.fetchMe);
  const logout = useStaffStore((state) => state.logout);

  useEffect(() => {
    if (ready) fetchMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ready]);

  if (!ready) return null; // checking auth, or redirecting

  const navItems = staff?.role === "owner" ? [...NAV_ITEMS, ...OWNER_NAV_ITEMS] : NAV_ITEMS;

  return (
    <div className="min-h-screen bg-bg">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
          <span className="text-lg font-semibold text-ink">Kovilpatti Silks — Admin</span>
          <nav className="flex flex-1 gap-1">
            {navItems.map((item) => (
              <Link
                key={item.href}
                href={item.href}
                className={`rounded-md px-3 py-1.5 text-sm ${
                  isNavItemActive(pathname, item.href) ? "bg-accent text-accent-ink" : "text-ink-soft hover:bg-bg"
                }`}
              >
                {item.label}
              </Link>
            ))}
          </nav>
          <span className="text-xs text-ink-soft">
            {staff?.name} · {staff?.role}
          </span>
          <button type="button" onClick={logout} className="text-xs text-ink-soft underline">
            Sign out
          </button>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </div>
  );
}
