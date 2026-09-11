/** Store settings & pin-code serviceability — Module 14 / Module 2.6.
 * Owner-only throughout (`require_owner`): business/tax/COD/return-policy
 * configuration and payout bank details are store-wide, financially
 * sensitive settings, not day-to-day fulfillment work.
 *
 * `bank_details` is write-only from here: `StoreSettingsOut` only ever
 * returns a masked account number (`BankDetailsMaskedOut`), never the real
 * one, so there's nothing to prefill a bank-details edit form with — see
 * settings/page.tsx's separate, always-blank "update bank details" form.
 */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type StoreSettings = ApiComponents["schemas"]["StoreSettingsOut"];
export type StoreSettingsUpdateInput = ApiComponents["schemas"]["StoreSettingsUpdateIn"];
export type BankDetailsInput = ApiComponents["schemas"]["BankDetailsIn"];
export type ServiceablePincode = ApiComponents["schemas"]["ServiceablePincodeOut"];
export type ServiceablePincodeCreateInput = ApiComponents["schemas"]["ServiceablePincodeIn"];
export type ServiceablePincodeUpdateInput = ApiComponents["schemas"]["ServiceablePincodeUpdateIn"];

export async function getStoreSettings(): Promise<StoreSettings> {
  const { data } = await staffApi.get<StoreSettings>("/settings");
  return data;
}

export async function updateStoreSettings(input: StoreSettingsUpdateInput): Promise<StoreSettings> {
  const { data } = await staffApi.put<StoreSettings>("/settings", input);
  return data;
}

export async function updateBankDetails(bankDetails: BankDetailsInput): Promise<StoreSettings> {
  const { data } = await staffApi.put<StoreSettings>("/settings", { bank_details: bankDetails });
  return data;
}

export async function listServiceablePincodes(): Promise<ServiceablePincode[]> {
  const { data } = await staffApi.get<ServiceablePincode[]>("/settings/pincodes");
  return data;
}

export async function createServiceablePincode(input: ServiceablePincodeCreateInput): Promise<ServiceablePincode> {
  const { data } = await staffApi.post<ServiceablePincode>("/settings/pincodes", input);
  return data;
}

export async function updateServiceablePincode(
  pincodeId: number,
  input: ServiceablePincodeUpdateInput,
): Promise<ServiceablePincode> {
  const { data } = await staffApi.patch<ServiceablePincode>(`/settings/pincodes/${pincodeId}`, input);
  return data;
}
