/** CRM — customer admin list/detail, Module 11.1 (WP14). Wallet
 * view/adjust live here too since they're customer-scoped and shown
 * from the same detail page, not a separate section. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type CustomerListItem = ApiComponents["schemas"]["CustomerAdminListItemOut"];
export type CustomerDetail = ApiComponents["schemas"]["CustomerAdminDetailOut"];
export type WalletStatement = ApiComponents["schemas"]["WalletStatementOut"];
export type WalletAdjustInput = ApiComponents["schemas"]["WalletAdjustIn"];

export async function listCustomers(params: { search?: string; limit?: number; offset?: number } = {}): Promise<{
  items: CustomerListItem[];
  total: number;
}> {
  const { data } = await staffApi.get<ApiComponents["schemas"]["CustomerAdminListOut"]>("/customers/admin", {
    params: { search: params.search, limit: params.limit, offset: params.offset },
  });
  return { items: data.items, total: data.total };
}

export async function getCustomer(customerId: string): Promise<CustomerDetail> {
  const { data } = await staffApi.get<CustomerDetail>(`/customers/admin/${customerId}`);
  return data;
}

export async function getCustomerWallet(customerId: string): Promise<WalletStatement> {
  const { data } = await staffApi.get<WalletStatement>(`/wallet/admin/customers/${customerId}`);
  return data;
}

// Owner-only on the backend (require_owner) — viewing a wallet is
// require_any_staff, but crediting/debiting one is unbounded free
// money with no state-machine guardrail, closer to the "financial"
// carve-out Module 13.1 reserves for the owner (wallet/router.py's own
// docstring). The customer detail page hides this form for non-owners
// rather than leaving it clickable to 403.
export async function adjustWallet(customerId: string, input: WalletAdjustInput): Promise<WalletStatement> {
  const { data } = await staffApi.post<WalletStatement>(`/wallet/admin/customers/${customerId}/adjust`, input);
  return data;
}
