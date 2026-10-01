import type { Customer } from "@/lib/api/account";
import { serverGet } from "@/lib/api/server";
import { ProfileView } from "./ProfileView";

export default async function ProfilePage() {
  const customer = await serverGet<Customer>("customer", "/customers/me", { returnTo: "/account" });
  return <ProfileView initialCustomer={customer} />;
}
