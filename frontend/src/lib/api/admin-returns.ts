/** Return/exchange admin queue — Module 4.4/10.6 (WP12). The
 * customer-facing "request a return" call lives on orders.ts (F5); this
 * covers the admin queue + resolution only. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Return = ApiComponents["schemas"]["ReturnOut"];
export type ReturnStatus = ApiComponents["schemas"]["ReturnStatus"];
export type RefundType = ApiComponents["schemas"]["RefundType"];

export async function listReturns(status?: ReturnStatus): Promise<Return[]> {
  const { data } = await staffApi.get<Return[]>("/returns/admin", { params: { status } });
  return data;
}

export async function resolveReturn(
  returnId: string,
  input: { approve: boolean; refundType?: RefundType; note?: string },
): Promise<Return> {
  const { data } = await staffApi.patch<Return>(`/returns/admin/${returnId}/resolve`, {
    approve: input.approve,
    refund_type: input.refundType,
    note: input.note,
  });
  return data;
}
