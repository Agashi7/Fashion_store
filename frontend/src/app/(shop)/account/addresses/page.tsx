import type { Address } from "@/lib/api/account";
import { serverGet } from "@/lib/api/server";
import { AddressesView } from "./AddressesView";

export default async function AddressesPage() {
  const addresses = await serverGet<Address[]>("customer", "/customers/me/addresses", { returnTo: "/account/addresses" });
  return <AddressesView initialAddresses={addresses} />;
}
