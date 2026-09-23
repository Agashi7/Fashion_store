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

from app.core.logging import get_logger
from app.modules.customers.models import Customer
from app.modules.orders.models import Order, OrderStatus
from app.modules.settings.service import get_or_create_settings
from app.tasks.notification_tasks import send_email_template, send_whatsapp_template

logger = get_logger(__name__)

_STATUS_TEMPLATES: dict[OrderStatus, str] = {
    OrderStatus.CONFIRMED: "order_confirmed",
    OrderStatus.SHIPPED: "order_shipped",
    OrderStatus.DELIVERED: "order_delivered",
    OrderStatus.CANCELLED: "order_cancelled",
    # PACKED, OUT_FOR_DELIVERY, RETURNED have no template in the spec's
    # WhatsApp flow list — no send for those transitions.
}


def notify_order_status(db: Session, order: Order) -> None:
    """Call only after the status change is committed.

    A pentest pass found `.delay()` — a synchronous call to the broker,
    not a fire-and-forget in-process action — was never guarded here:
    a broker failure (Redis down, a network blip) raised straight out
    of this function, into a caller that had *already committed* the
    order's own status change. The caller had no way to distinguish
    that from a real failure of the state change itself, so it surfaced
    as a 500 to whoever triggered it; retrying the same request then
    hit the order's own state machine on an already-transitioned order
    and got a 409 instead — and since the WhatsApp `.delay()` call
    above always ran first, its failure meant the email backup right
    below it never even got a chance to queue. Each queue attempt is
    now independently guarded: a failure to queue one channel is
    logged and never blocks the other, and neither can ever propagate
    back to a caller for whom the order change is already durable.
    """
    template_name = _STATUS_TEMPLATES.get(order.status)
    if template_name is None or not order.customer_id:
        return
    customer = db.get(Customer, order.customer_id)
    if customer is None:
        return
    try:
        send_whatsapp_template.delay(
            to=customer.phone,
            template_name=template_name,
            params={"order_id": order.id, "tracking_number": order.tracking_number or ""},
            customer_id=customer.id,
            order_id=order.id,
        )
    except Exception:
        logger.exception(
            "whatsapp_notify_queue_failed", extra={"order_id": order.id, "template_name": template_name}
        )
    if customer.email:
        settings_row = get_or_create_settings(db)
        try:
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
        except Exception:
            logger.exception(
                "email_notify_queue_failed", extra={"order_id": order.id, "template_name": template_name}
            )
