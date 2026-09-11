/** DPDP data export/deletion admin queue — Module 5.4 (WP18).
 * Owner-only throughout: an export hands over a customer's full
 * profile/orders/reviews in one file, and a deletion is a one-way
 * anonymisation — closer to the "financial reports and sensitive
 * settings" carve-out than day-to-day fulfillment work. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type DataRequest = ApiComponents["schemas"]["DataRequestOut"];
export type DataRequestStatus = ApiComponents["schemas"]["DataRequestStatus"];

export async function listDataRequestsAdmin(status?: DataRequestStatus): Promise<DataRequest[]> {
  const { data } = await staffApi.get<DataRequest[]>("/data-requests/admin", { params: { status } });
  return data;
}

/** Not a typed response_model on the backend — a raw JSON file
 * download (Content-Disposition: attachment) — so this is fetched as a
 * blob and handed back as an object URL, same pattern as the catalog
 * CSV export and order PDFs. */
export async function exportDataRequest(requestId: string): Promise<string> {
  const { data } = await staffApi.post<Blob>(`/data-requests/admin/${requestId}/export`, null, { responseType: "blob" });
  return URL.createObjectURL(data);
}

export async function anonymizeDataRequest(requestId: string): Promise<DataRequest> {
  const { data } = await staffApi.post<DataRequest>(`/data-requests/admin/${requestId}/anonymize`);
  return data;
}

export async function rejectDataRequest(requestId: string, reason: string): Promise<DataRequest> {
  const { data } = await staffApi.patch<DataRequest>(`/data-requests/admin/${requestId}/reject`, { reason });
  return data;
}
