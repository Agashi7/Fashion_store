"""Maps an order status to its WhatsApp template and queues the send.

Ref: Module 4.5 — "Fires at every major status change: placed, confirmed,
shipped, out for delivery, delivered, cancelled, and refund processed."
Every place an order's status actually changes (placement's immediate-COD
path, self-service cancellation, and WP08's admin status updates) calls
this one function afterward, so the status->template mapping is never
duplicated — and never called before the transaction that made the change
durable has actually committed.
"""
from sqlalchemy.orm import Session

from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderStatus
from app.tasks.notification_tasks import send_whatsapp_template

_STATUS_TEMPLATES: dict[OrderStatus, str] = {
    OrderStatus.CONFIRMED: "order_confirmed",
    OrderStatus.SHIPPED: "order_shipped",
    OrderStatus.DELIVERED: "order_delivered",
    OrderStatus.CANCELLED: "order_cancelled",
    # PACKED, OUT_FOR_DELIVERY, RETURNED have no template in the spec's
    # WhatsApp flow list — no send for those transitions.
}


def notify_order_status(db: Session, order: Order) -> None:
    """Call only after the status change is committed."""
    template_name = _STATUS_TEMPLATES.get(order.status)
    if template_name is None or not order.customer_id:
        return
    customer = db.get(Customer, order.customer_id)
    if customer is None:
        return
    send_whatsapp_template.delay(
        to=customer.phone,
        template_name=template_name,
        params={"order_id": order.id, "tracking_number": order.tracking_number or ""},
        customer_id=customer.id,
        order_id=order.id,
    )
