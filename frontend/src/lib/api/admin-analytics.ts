/** F20 — real storefront traffic/conversion numbers for the admin
 * dashboard (see backend app/modules/analytics/ for what this is and
 * isn't tracking). `require_any_staff` on the backend, same as the
 * customer list this sits alongside. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type CustomerOverview = ApiComponents["schemas"]["CustomerOverviewOut"];

export async function getCustomerOverview(days = 7): Promise<CustomerOverview> {
  const { data } = await staffApi.get<CustomerOverview>("/analytics/customer-overview", { params: { days } });
  return data;
}
