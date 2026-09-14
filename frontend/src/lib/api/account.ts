/**
 * Profile + address book — `(shop)/account/` (Module 5, 2.5). All under
 * `/customers/me...`, all customer-audience, all requiring login (unlike
 * cart, there's no guest path here at all).
 */
import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Customer = ApiComponents["schemas"]["CustomerOut"];
export type Address = ApiComponents["schemas"]["AddressOut"];
export type AddressInput = ApiComponents["schemas"]["AddressIn"];
export type AddressUpdate = ApiComponents["schemas"]["AddressUpdateIn"];

export async function getMe(): Promise<Customer> {
  const { data } = await customerApi.get<Customer>("/customers/me");
  return data;
}

export async function updateProfile(input: { name?: string; email?: string; preferredLanguage?: "en" | "ta" }): Promise<Customer> {
  const { data } = await customerApi.patch<Customer>("/customers/me", {
    name: input.name,
    email: input.email,
    preferred_language: input.preferredLanguage,
  });
  return data;
}

export async function setMarketingConsent(optedIn: boolean): Promise<Customer> {
  const { data } = await customerApi.post<Customer>("/customers/me/marketing-consent", { opted_in: optedIn });
  return data;
}

/** F17 — same Cloudinary wrapper and multipart pattern the admin
 * product-image uploader already uses (lib/api/admin-catalog.ts). */
export async function uploadAvatar(file: File): Promise<Customer> {
  const form = new FormData();
  form.set("file", file);
  const { data } = await customerApi.post<Customer>("/customers/me/avatar", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

export async function removeAvatar(): Promise<Customer> {
  const { data } = await customerApi.delete<Customer>("/customers/me/avatar");
  return data;
}

export async function listAddresses(): Promise<Address[]> {
  const { data } = await customerApi.get<Address[]>("/customers/me/addresses");
  return data;
}

export async function createAddress(input: AddressInput): Promise<Address> {
  const { data } = await customerApi.post<Address>("/customers/me/addresses", input);
  return data;
}

export async function updateAddress(addressId: string, input: AddressUpdate): Promise<Address> {
  const { data } = await customerApi.patch<Address>(`/customers/me/addresses/${addressId}`, input);
  return data;
}

export async function deleteAddress(addressId: string): Promise<void> {
  await customerApi.delete(`/customers/me/addresses/${addressId}`);
}
