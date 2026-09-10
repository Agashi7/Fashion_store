"""Payment order creation + Razorpay webhook receiver.

Ref: Master Plan WP06-T32/T33. The webhook route is intentionally
unauthenticated (Razorpay calls it directly) — its signature check IS the
authentication (`gateway.verify_webhook_signature`).
"""
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_optional_customer
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.payments import service
from app.modules.payments.gateway import PaymentGateway, get_payment_gateway
from app.modules.payments.schemas import CreatePaymentOrderIn, CreatePaymentOrderOut

router = APIRouter(prefix="/payments", tags=["payments"])


@router.post("/create-order", response_model=CreatePaymentOrderOut)
def create_payment_order(
    payload: CreatePaymentOrderIn,
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
    gateway: PaymentGateway = Depends(get_payment_gateway),
) -> CreatePaymentOrderOut:
    order = order_service.get_order_or_404(db, payload.order_id)
    if customer is not None:
        # A logged-in shopper can only pay for their own order.
        if order.customer_id != customer.id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    else:
        # Guest checkout (Module 2.3) has no session to check against —
        # the unguessable order_id is the de facto capability token here,
        # the same trust model guest order-status pages commonly use
        # elsewhere. Reject outright if this order actually belongs to a
        # registered (non-guest) account, which a guest request should
        # never be able to pay against.
        owner = db.get(Customer, order.customer_id) if order.customer_id else None
        if owner is None or not owner.is_guest:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return service.create_payment_order(db, order=order, gateway=gateway)


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def razorpay_webhook(
    request: Request,
    db: Session = Depends(get_db),
    gateway: PaymentGateway = Depends(get_payment_gateway),
    x_razorpay_signature: str = Header(default=""),
) -> dict:
    body = await request.body()
    service.handle_webhook_event(db, gateway=gateway, payload_body=body, signature=x_razorpay_signature)
    return {"status": "ok"}
