import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type WalletStatement = ApiComponents["schemas"]["WalletCustomerStatementOut"];

export async function getMyWallet(): Promise<WalletStatement> {
  const { data } = await customerApi.get<WalletStatement>("/wallet");
  return data;
}
