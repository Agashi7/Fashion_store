/** DPDP export/deletion requests — Module 5.4. */
import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type DataRequest = ApiComponents["schemas"]["DataRequestOut"];
export type DataRequestType = ApiComponents["schemas"]["DataRequestType"];

export async function listMyDataRequests(): Promise<DataRequest[]> {
  const { data } = await customerApi.get<DataRequest[]>("/data-requests");
  return data;
}

export async function createDataRequest(type: DataRequestType): Promise<DataRequest> {
  const { data } = await customerApi.post<DataRequest>("/data-requests", { type });
  return data;
}

// A pentest pass found a filed request had no way back — cancelling
// only ever worked from the admin side (a reject), never from the
// customer who filed it.
export async function cancelDataRequest(requestId: string): Promise<void> {
  await customerApi.delete(`/data-requests/${requestId}`);
}

/** A pentest pass found the export flow only ever handed the file to
 * staff's own browser — the customer whose data it is never actually
 * received it. Fetched as a blob and handed back as an object URL, same
 * pattern as the admin side's own exportDataRequest. */
export async function downloadMyExport(requestId: string): Promise<string> {
  const { data } = await customerApi.get<Blob>(`/data-requests/${requestId}/download`, { responseType: "blob" });
  return URL.createObjectURL(data);
}
