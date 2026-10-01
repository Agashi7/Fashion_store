"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import { AdminSidebar } from "@/components/admin/AdminSidebar";
import { AdminTopBar } from "@/components/admin/AdminTopBar";
import { checkAuthOnMount, useIsAuthenticated } from "@/lib/auth/tokens";
import { useStaffStore } from "@/store/staff-store";

// Same auth-guard shape as components/shop/AccountShell.tsx, including the same
// fix for the same bug: a hard load straight into /admin/* hits
// useIsAuthenticated()'s SSR-safe "false" before its real value lands,
// so the mount check goes through checkAuthOnMount() (a direct
// localStorage read) instead of trusting that hook alone. See
// lib/auth/tokens.ts's doc comment and the F5 README notes for why.
//
// F20: a sidebar + topbar shell (AdminSidebar/AdminTopBar), replacing
// the single-row top nav every admin page shared before — real routes
// and the real require_any_staff/require_owner split are unchanged
// (see lib/admin/nav.ts), just regrouped visually to match the Figma
// dashboard kit the user pointed at.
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

  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  if (!ready) return null; // checking auth, or redirecting

  return (
    <div className="flex min-h-screen bg-bg">
      <AdminSidebar
        staff={staff}
        onLogout={logout}
        mobileOpen={mobileNavOpen}
        onCloseMobile={() => setMobileNavOpen(false)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <AdminTopBar staff={staff} onOpenMenu={() => setMobileNavOpen(true)} />
        <main className="flex-1 px-4 py-6 sm:px-6">{children}</main>
      </div>
    </div>
  );
}
