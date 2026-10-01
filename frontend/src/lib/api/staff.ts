/** Staff/owner account + team management — Module 13.1. Two hardcoded
 * roles (owner/staff), route-level checks only, no permissions engine
 * (Resolution Note #1 / Master Plan D1). */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Staff = ApiComponents["schemas"]["StaffOut"];
export type StaffRole = ApiComponents["schemas"]["StaffRole"];
export type StaffCreateInput = ApiComponents["schemas"]["StaffCreateRequest"];
export type StaffUpdateInput = ApiComponents["schemas"]["StaffUpdateRequest"];

export async function getMe(): Promise<Staff> {
  const { data } = await staffApi.get<Staff>("/staff/me");
  return data;
}

/** Owner-only (require_owner at the router level) — a staff caller gets
 * a 403, which the team page below reads as "not permitted to manage
 * the team" rather than a generic error. */
export async function listStaff(): Promise<Staff[]> {
  const { data } = await staffApi.get<Staff[]>("/staff");
  return data;
}

export async function createStaff(input: StaffCreateInput): Promise<Staff> {
  const { data } = await staffApi.post<Staff>("/staff", input);
  return data;
}

export async function updateStaff(staffId: string, input: StaffUpdateInput): Promise<Staff> {
  const { data } = await staffApi.patch<Staff>(`/staff/${staffId}`, input);
  return data;
}

export type StaffWorkload = ApiComponents["schemas"]["StaffWorkloadOut"];

/** What needs doing today — counts and stock levels only. Any staff member can
 * read it; revenue stays owner-only under /reporting. */
export async function getStaffWorkload(): Promise<StaffWorkload> {
  const { data } = await staffApi.get<StaffWorkload>("/staff/workload");
  return data;
}
