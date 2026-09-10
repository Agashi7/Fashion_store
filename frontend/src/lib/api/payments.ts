import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type CreatePaymentOrderResult = ApiComponents["schemas"]["CreatePaymentOrderOut"];

/** Also callable for a guest — payments/router.py trusts the unguessable
 * order_id as a capability token when there's no session to check
 * against, same as the rest of the guest-checkout flow. */
export async function createPaymentOrder(orderId: string): Promise<CreatePaymentOrderResult> {
  const { data } = await customerApi.post<CreatePaymentOrderResult>("/payments/create-order", { order_id: orderId });
  return data;
}
