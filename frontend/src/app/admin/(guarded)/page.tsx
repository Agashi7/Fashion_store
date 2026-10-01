import type { DashboardSummary } from "@/lib/api/dashboard";
import type { Staff, StaffWorkload } from "@/lib/api/staff";
import { serverGet } from "@/lib/api/server";
import { DashboardView } from "./DashboardView";

// Server-rendered (F78): the dashboard arrives with its numbers in the HTML.
// The owner gets the revenue summary; staff get the non-financial workload
// (F80) — revenue is owner-only data, so it is never fetched for them.
export default async function AdminDashboardPage() {
  const staff = await serverGet<Staff>("staff", "/staff/me", { returnTo: "/admin" });
  if (staff.role === "owner") {
    const summary = await serverGet<DashboardSummary>("staff", "/reporting/dashboard", { returnTo: "/admin" });
    return <DashboardView initialStaff={staff} initialSummary={summary} initialWorkload={null} />;
  }
  const workload = await serverGet<StaffWorkload>("staff", "/staff/workload", { returnTo: "/admin" });
  return <DashboardView initialStaff={staff} initialSummary={null} initialWorkload={workload} />;
}
