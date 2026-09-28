/** Read-only audit trail — Module 13.2. Owner-only
 * (`require_owner`): every staff-attributed write across the admin
 * app (coupon create/update, store settings, pincode changes, order
 * status transitions, banner/CMS edits, ...) calls
 * `app.modules.audit.service.record_audit(...)`, which lands here. This
 * is the one place to see who changed what, when.
 */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type AuditLogEntry = ApiComponents["schemas"]["AuditLogOut"];
export type AuditLogStats = ApiComponents["schemas"]["AuditLogStatsOut"];
export type AuditLogFacets = ApiComponents["schemas"]["AuditLogFacetsOut"];

export interface AuditLogFilters {
  entityType?: string;
  entityId?: string;
  action?: string;
  // A pentest pass found no way to narrow an investigation to one staff
  // member or a date range at all.
  staffId?: string;
  dateFrom?: string;
  dateTo?: string;
  limit?: number;
  offset?: number;
}

export async function listAuditLog(filters: AuditLogFilters = {}): Promise<AuditLogEntry[]> {
  const { data } = await staffApi.get<AuditLogEntry[]>("/audit-log", {
    params: {
      entity_type: filters.entityType || undefined,
      entity_id: filters.entityId || undefined,
      action: filters.action || undefined,
      staff_id: filters.staffId || undefined,
      date_from: filters.dateFrom || undefined,
      date_to: filters.dateTo || undefined,
      limit: filters.limit ?? 50,
      offset: filters.offset ?? 0,
    },
  });
  return data;
}

/** No "failed operation" concept exists anywhere in this trail —
 * record_audit() only ever runs after its mutation already succeeded —
 * so `delete_operations` (a real count of destructive actions) stands
 * in for the "risk to watch" figure a Failed Operations KPI would be. */
export async function getAuditLogStats(): Promise<AuditLogStats> {
  const { data } = await staffApi.get<AuditLogStats>("/audit-log/stats");
  return data;
}

/** Real distinct entity_type/action values seen so far, for the filter
 * dropdowns — not a hardcoded list that would drift as new modules
 * start calling record_audit(). */
export async function getAuditLogFacets(): Promise<AuditLogFacets> {
  const { data } = await staffApi.get<AuditLogFacets>("/audit-log/facets");
  return data;
}
