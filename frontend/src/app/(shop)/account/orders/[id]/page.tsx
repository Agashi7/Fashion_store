import type { Order } from "@/lib/api/orders";
import { serverGet } from "@/lib/api/server";
import { OrderDetailView } from "./OrderDetailView";

export default async function OrderDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const order = await serverGet<Order>("customer", `/orders/${encodeURIComponent(id)}`, {
    returnTo: `/account/orders/${id}`,
    notFoundOn404: true,
  });
  return <OrderDetailView id={id} initialOrder={order} />;
}
