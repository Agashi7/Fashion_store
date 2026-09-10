"""Order placement + self-service order management.

Route group: `(shop)/checkout/` (placement) and `(shop)/account/orders`
(Reconciled Spec Frontend route table) — Module 2.4/4.1/4.3.

Guest orders have no follow-up authenticated lookup endpoint in v1: a guest
has no session to prove which order is theirs, and neither source document
specifies a token-less "track my order" mechanism (e.g. order id + phone).
A guest's only view of their order is the `place_order` response itself
and the WhatsApp/SMS status notifications (Module 4.5) — a real gap worth
raising with the stakeholder if guest order tracking turns out to matter,
not something to invent an auth-bypass for here.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, get_optional_customer
from app.modules.cart.models import Cart
from app.modules.cart.router import get_current_cart
from app.modules.customers.models import Customer
from app.modules.orders import service
from app.modules.orders.models import Order
from app.modules.orders.schemas import OrderOut, PlaceOrderIn
from app.modules.payments.models import Payment
from app.modules.products.models import Product, ProductVariant

router = APIRouter(prefix="/orders", tags=["orders"])


def _to_out(db: Session, order: Order) -> OrderOut:
    items_out = []
    for item in order.items:
        variant = db.get(ProductVariant, item.variant_id)
        product = db.get(Product, variant.product_id) if variant else None
        items_out.append(
            {
                "id": item.id,
                "variant_id": item.variant_id,
                "product_name": product.name if product else "",
                "size": variant.size if variant else "",
                "color": variant.color if variant else "",
                "quantity": item.quantity,
                "price_at_purchase": float(item.price_at_purchase),
                "line_total": float(item.price_at_purchase) * item.quantity,
            }
        )
    payment = db.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one_or_none()
    return OrderOut(
        id=order.id,
        status=order.status,
        subtotal=float(order.subtotal),
        discount=float(order.discount),
        cgst_amount=float(order.cgst_amount),
        sgst_amount=float(order.sgst_amount),
        igst_amount=float(order.igst_amount),
        tax_type=order.tax_type,
        total=float(order.total),
        coupon_code=order.coupon_code,
        items=items_out,
        status_history=[
            {
                "status": log.status,
                "note": log.note,
                "changed_at": log.changed_at,
                "changed_by_staff_id": log.changed_by_staff_id,
            }
            for log in order.status_logs
        ],
        created_at=order.created_at,
        payment_type=payment.payment_type if payment else None,
        razorpay_order_id=payment.razorpay_order_id if payment else None,
    )


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: PlaceOrderIn,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = service.place_order(db, cart=cart, customer=customer, payload=payload)
    return _to_out(db, order)


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: str, customer: Customer | None = Depends(get_optional_customer), db: Session = Depends(get_db)
) -> OrderOut:
    order = service.get_order_or_404(db, order_id)
    if customer is None or order.customer_id != customer.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return _to_out(db, order)


@router.get("", response_model=list[OrderOut])
def list_my_orders(
    customer: Customer | None = Depends(get_optional_customer), db: Session = Depends(get_db)
) -> list[OrderOut]:
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_logs))
        .where(Order.customer_id == customer.id)
        .order_by(Order.created_at.desc())
    )
    orders = db.execute(stmt).scalars().all()
    return [_to_out(db, o) for o in orders]


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: str, customer: Customer | None = Depends(get_optional_customer), db: Session = Depends(get_db)
) -> OrderOut:
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    order = service.get_order_or_404(db, order_id)
    order = service.self_service_cancel(db, order, customer_id=customer.id)
    return _to_out(db, order)
