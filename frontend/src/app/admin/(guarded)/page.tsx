import type { DashboardSummary } from "@/lib/api/dashboard";
import type { Staff } from "@/lib/api/staff";
import { serverGet } from "@/lib/api/server";
import { DashboardView } from "./DashboardView";

// Server-rendered (F78): the owner's dashboard arrives with its numbers in the
// HTML. Staff (non-owner) get the fulfilment shortcut, which is not
// owner-only data, so no summary is fetched for them.
export default async function AdminDashboardPage() {
  const staff = await serverGet<Staff>("staff", "/staff/me", { returnTo: "/admin" });
  const summary =
    staff.role === "owner"
      ? await serverGet<DashboardSummary>("staff", "/reporting/dashboard", { returnTo: "/admin" })
      : null;
  return <DashboardView initialStaff={staff} initialSummary={summary} />;
}
