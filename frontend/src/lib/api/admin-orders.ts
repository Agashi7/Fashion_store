/**
 * Admin order fulfillment queue — Module 10. `staffApi`, not
 * `customerApi`: every one of these requires `require_any_staff` (owner
 * or staff), never a customer token.
 */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";
import type { Order } from "@/lib/api/cart";

export type { Order };
export type OrderStatus = ApiComponents["schemas"]["OrderStatus"];
export type PaymentType = ApiComponents["schemas"]["PaymentType"];
// F23 — the real Payment row's status (paid/pending/failed/...), now
// surfaced on OrderOut for the admin Orders page's Payment Status column.
export type PaymentStatus = ApiComponents["schemas"]["PaymentStatus"];
export type CourierAssignInput = ApiComponents["schemas"]["CourierAssignIn"];

export interface AdminOrderFilters {
  status?: OrderStatus;
  paymentType?: PaymentType;
  dateFrom?: string;
  dateTo?: string;
  pincode?: string;
}

// The forward status sequence orders/service.py enforces
// (_ALLOWED_TRANSITIONS) — mirrored here only to decide which options the
// status dropdown *offers*; the backend's own 409 on an illegal
// transition is the actual enforcement, same pattern as the storefront's
// CANCELLABLE_STATUSES guess.
export const ALLOWED_NEXT_STATUSES: Record<OrderStatus, OrderStatus[]> = {
  placed: ["confirmed", "cancelled"],
  confirmed: ["packed", "cancelled"],
  packed: ["shipped"],
  shipped: ["out_for_delivery"],
  out_for_delivery: ["delivered"],
  delivered: ["returned"],
  cancelled: [],
  returned: [],
};

export async function listAdminOrders(filters: AdminOrderFilters = {}): Promise<Order[]> {
  const { data } = await staffApi.get<Order[]>("/orders/admin", {
    params: {
      status: filters.status,
      payment_type: filters.paymentType,
      date_from: filters.dateFrom,
      date_to: filters.dateTo,
      pincode: filters.pincode,
    },
  });
  return data;
}

// There's no `GET /orders/admin/{id}` — the queue list is the only admin
// read endpoint, so the detail page finds its order in a freshly-fetched
// list rather than a dedicated lookup. (Deliberate backend gap, same as
// the storefront's guest-order-tracking note in orders/router.py — noted
// in README rather than routed around with something like /orders/{id}.)
export async function getAdminOrder(orderId: string): Promise<Order | undefined> {
  const orders = await listAdminOrders();
  return orders.find((o) => o.id === orderId);
}

export async function updateOrderStatus(orderId: string, status: OrderStatus, note?: string): Promise<Order> {
  const { data } = await staffApi.patch<Order>(`/orders/admin/${orderId}/status`, { status, note });
  return data;
}

export async function assignCourier(orderId: string, input: CourierAssignInput): Promise<Order> {
  const { data } = await staffApi.patch<Order>(`/orders/admin/${orderId}/courier`, input);
  return data;
}

export type AdminDocument = "invoice" | "packing-slip" | "shipping-label";

/** PDF endpoints need the staff Bearer token, so a plain `<a href>`
 * won't authenticate — fetched as a blob and handed to the caller as an
 * object URL to open/download instead. */
export async function fetchOrderDocument(orderId: string, doc: AdminDocument): Promise<string> {
  const { data } = await staffApi.get<Blob>(`/orders/admin/${orderId}/${doc}.pdf`, { responseType: "blob" });
  return URL.createObjectURL(data);
}
