"""Maps an order status to its WhatsApp/email templates and queues the
sends.

Ref: Module 4.5 — "Fires at every major status change: placed, confirmed,
shipped, out for delivery, delivered, cancelled, and refund processed."
Every place an order's status actually changes (placement's immediate-COD
path, self-service cancellation, and WP08's admin status updates) calls
this one function afterward, so the status->template mapping is never
duplicated — and never called before the transaction that made the change
durable has actually committed.

Ref: Module 4.6 (WP19) — email backs up WhatsApp at the same trigger
points, only when the customer has an email on file (most don't, for a
COD/WhatsApp-first audience). Deliberately not importing
orders/service.py here for the display name / settings lookups this
needs: orders/service.py imports *this* module (`notify_order_status`),
so importing back would be a circular import — the couple of lines this
needs are inlined below instead.
"""
from sqlalchemy.orm import Session

from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderStatus
from app.modules.settings.service import get_or_create_settings
from app.tasks.notification_tasks import send_email_template, send_whatsapp_template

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
    if customer.email:
        settings_row = get_or_create_settings(db)
        send_email_template.delay(
            to=customer.email,
            template_name=template_name,
            context={
                "order_id": order.id,
                "customer_name": customer.name or "Customer",
                "total": float(order.total),
                "tracking_number": order.tracking_number or "",
                "courier_partner": order.courier_partner or "",
                "business_name": settings_row.business_name or "The Store",
            },
            customer_id=customer.id,
            order_id=order.id,
            attach_invoice=(order.status == OrderStatus.CONFIRMED),
        )
