/**
 * Order history/detail/self-cancel/return-request — `(shop)/account/orders`.
 * Moved here from Phase F4 (see frontend/README.md): every one of these
 * requires a logged-in customer, with no guest path at all.
 */
import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";
import type { Order } from "@/lib/api/cart";

export type { Order };
export type ReturnReason = ApiComponents["schemas"]["ReturnReason"];
export type Return = ApiComponents["schemas"]["ReturnOut"];

export async function listMyOrders(): Promise<Order[]> {
  const { data } = await customerApi.get<Order[]>("/orders");
  return data;
}

export async function getOrder(orderId: string): Promise<Order> {
  const { data } = await customerApi.get<Order>(`/orders/${orderId}`);
  return data;
}

export async function cancelOrder(orderId: string): Promise<Order> {
  const { data } = await customerApi.post<Order>(`/orders/${orderId}/cancel`);
  return data;
}

/** Multipart, not JSON — the backend accepts an optional photo file
 * alongside the form fields (Module 4.4: expected for damaged/wrong-item
 * claims, not required for every reason). */
export async function requestReturn(input: {
  orderId: string;
  orderItemId: string;
  reason: ReturnReason;
  photo?: File | null;
}): Promise<Return> {
  const form = new FormData();
  form.set("order_item_id", input.orderItemId);
  form.set("reason", input.reason);
  if (input.photo) form.set("photo", input.photo);
  const { data } = await customerApi.post<Return>(`/orders/${input.orderId}/return`, form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}
