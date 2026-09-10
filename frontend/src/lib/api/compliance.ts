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
