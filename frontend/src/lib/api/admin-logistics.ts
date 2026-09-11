/** COD cash reconciliation — Module 10.5 (WP11). Tracks cash a courier
 * collects on delivery against cash actually handed back to the store;
 * courier *assignment* itself lives on the orders admin API (F6), not
 * here — this only tracks the cash side. One row per COD order, created
 * at placement time, so the queue lists every COD order from day one. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type CODRemittance = ApiComponents["schemas"]["CODRemittanceOut"];
export type CODRemittanceStatus = ApiComponents["schemas"]["CODRemittanceStatus"];

export async function listRemittances(status?: CODRemittanceStatus): Promise<CODRemittance[]> {
  const { data } = await staffApi.get<CODRemittance[]>("/logistics/cod-remittances", { params: { status } });
  return data;
}

export async function markCollected(orderId: string, collectedAmount: number, courierPartner?: string): Promise<CODRemittance> {
  const { data } = await staffApi.post<CODRemittance>(`/logistics/cod-remittances/${orderId}/collect`, {
    collected_amount: collectedAmount,
    courier_partner: courierPartner || undefined,
  });
  return data;
}

export async function recordRemittance(orderId: string, remittedAmount: number): Promise<CODRemittance> {
  const { data } = await staffApi.post<CODRemittance>(`/logistics/cod-remittances/${orderId}/remit`, {
    remitted_amount: remittedAmount,
  });
  return data;
}
