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

export interface AuditLogFilters {
  entityType?: string;
  entityId?: string;
  limit?: number;
  offset?: number;
}

export async function listAuditLog(filters: AuditLogFilters = {}): Promise<AuditLogEntry[]> {
  const { data } = await staffApi.get<AuditLogEntry[]>("/audit-log", {
    params: {
      entity_type: filters.entityType || undefined,
      entity_id: filters.entityId || undefined,
      limit: filters.limit ?? 50,
      offset: filters.offset ?? 0,
    },
  });
  return data;
}
