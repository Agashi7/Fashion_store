/** Owner-only reporting dashboard — Module 8. The whole `/reporting`
 * router is `require_owner`, not `require_any_staff` (revenue is
 * explicitly carved out of the Staff role, Module 13.1), so a
 * non-owner calling this gets a 403 — the admin home page below reads
 * that as "show the fulfillment shortcut instead" rather than an error. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type DashboardSummary = ApiComponents["schemas"]["DashboardSummaryOut"];

export async function getDashboardSummary(): Promise<DashboardSummary> {
  const { data } = await staffApi.get<DashboardSummary>("/reporting/dashboard");
  return data;
}
