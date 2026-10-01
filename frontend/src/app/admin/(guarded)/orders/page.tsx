import type { Order } from "@/lib/api/admin-orders";
import { serverGet } from "@/lib/api/server";
import { OrdersView } from "./OrdersView";

// The unfiltered queue arrives in the HTML (F78); filters, sorting, selection
// and status changes stay client-side in OrdersView.
export default async function AdminOrdersPage() {
  const orders = await serverGet<Order[]>("staff", "/orders/admin", { returnTo: "/admin/orders" });
  return <OrdersView initialOrders={orders} />;
}
