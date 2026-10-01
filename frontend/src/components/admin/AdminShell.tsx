"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { AdminSidebar } from "@/components/admin/AdminSidebar";
import { AdminTopBar } from "@/components/admin/AdminTopBar";
import { OwnerOnlyNotice } from "@/components/admin/OwnerOnlyNotice";
import { getPageTitle, isOwnerOnlyPath } from "@/lib/admin/nav";
import type { Staff } from "@/lib/api/staff";
import { isAuthenticated, useIsAuthenticated } from "@/lib/auth/tokens";
import { useStaffStore } from "@/store/staff-store";

// F20: a sidebar + topbar shell (AdminSidebar/AdminTopBar), replacing
// the single-row top nav every admin page shared before — real routes
// and the real require_any_staff/require_owner split are unchanged
// (see lib/admin/nav.ts), just regrouped visually to match the Figma
// dashboard kit the user pointed at.
export function AdminShell({ children, initialStaff = null }: { children: ReactNode; initialStaff?: Staff | null }) {
  const router = useRouter();
  const pathname = usePathname();
  const loggedIn = useIsAuthenticated("staff");
  // F78: proxy.ts has already turned away visitors with no session and the
  // server layout supplies the profile, so the shell renders in the server
  // HTML. This effect covers a session that ends mid-visit; it reads the
  // cookie itself because the hook is still at its server-safe "false"
  // during hydration.
  useEffect(() => {
    if (!loggedIn && !isAuthenticated("staff")) {
      router.replace(`/admin/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [loggedIn, pathname, router]);

  const storeStaff = useStaffStore((state) => state.staff);
  const staff = storeStaff ?? initialStaff;
  const fetchMe = useStaffStore((state) => state.fetchMe);
  const logout = useStaffStore((state) => state.logout);

  useEffect(() => {
    fetchMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  // F80: a staff (non-owner) account on an owner-only route gets an
  // explanation instead of the page. Children are not rendered at all, so no
  // owner-only request is made just to be refused. While the profile is still
  // unknown we render the page as before; the API enforces the role either way.
  const blocked = staff !== null && staff.role !== "owner" && isOwnerOnlyPath(pathname);

  return (
    <div className="flex min-h-screen bg-bg">
      <a href="#main-content" className="skip-link">
        Skip to content
      </a>
      <AdminSidebar
        staff={staff}
        onLogout={logout}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <AdminTopBar staff={staff} onOpenMenu={() => setMobileNavOpen(true)} />
        <main id="main-content" tabIndex={-1} className="flex-1 px-4 py-6 outline-none sm:px-6">
          {blocked ? <OwnerOnlyNotice section={getPageTitle(pathname)} /> : children}
        </main>
      </div>
    </div>
  );
}
