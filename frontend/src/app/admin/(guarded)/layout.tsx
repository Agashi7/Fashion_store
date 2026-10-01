import type { ReactNode } from "react";
import { AdminShell } from "@/components/admin/AdminShell";
import type { Staff } from "@/lib/api/staff";
import { serverGetOrNull } from "@/lib/api/server";

// Server layout (F78): the sidebar/top bar render with the staff profile (and
// therefore the role-gated nav) already in the HTML. proxy.ts guards the
// area; the API enforces every role regardless.
export default async function AdminLayout({ children }: { children: ReactNode }) {
  const staff = await serverGetOrNull<Staff>("staff", "/staff/me");
  return <AdminShell initialStaff={staff}>{children}</AdminShell>;
}
