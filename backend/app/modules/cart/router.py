"""Cart endpoints — Module 2.1/2.2/2.8.

A guest cart is identified by the `X-Guest-Cart-Token` header. The first
call from a fresh guest device sends no header; the response's
`guest_session_token` is what the frontend then persists (cookie/
localStorage) and sends back on every later request — this, plus the
per-request `get_or_create_cart` lookup, is what makes Module 2.1's "a
cart survives a closed tab" true for guests exactly as it is for accounts.
"""
from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_optional_customer
from app.modules.cart import service
from app.modules.cart.checkout import compute_checkout_quote
from app.modules.cart.checkout_schemas import CheckoutQuoteIn, CheckoutQuoteOut
from app.modules.cart.models import Cart
from app.modules.cart.schemas import (
    AddItemIn,
    ApplyCouponIn,
    CartOut,
    StockValidationOut,
    UpdateItemIn,
)
from app.modules.customers.models import Customer

router = APIRouter(prefix="/cart", tags=["cart"])


def get_current_cart(
    db: Session = Depends(get_db),
    customer: Customer | None = Depends(get_optional_customer),
    # `max_length` mirrors `Cart.guest_session_token`'s column width
    # (models.py). A pentest pass found this header went straight into
    # a String(64) INSERT unchecked — an over-length value crashed
    # GET/POST /cart, the store's single most-hit endpoint, with a raw
    # unauthenticated 500 instead of a clean 422. A real client's own
    # token is always exactly `_new_guest_token()`'s length, so nothing
    # legitimate is ever rejected here.
    x_guest_cart_token: str | None = Header(default=None, max_length=64),
) -> Cart:
    return service.get_or_create_cart(db, customer=customer, guest_session_token=x_guest_cart_token)


def _customer_id(customer: Customer | None) -> str | None:
    return customer.id if customer is not None else None


@router.get("", response_model=CartOut)
def get_cart(
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> CartOut:
    return service.get_cart_detail(db, cart, customer_id=_customer_id(customer))


@router.post("/items", response_model=CartOut)
def add_item(
    payload: AddItemIn,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> CartOut:
    cart = service.add_item(db, cart, variant_id=payload.variant_id, quantity=payload.quantity)
    return service.get_cart_detail(db, cart, customer_id=_customer_id(customer))


@router.patch("/items/{item_id}", response_model=CartOut)
def update_item(
    item_id: str,
    payload: UpdateItemIn,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> CartOut:
    cart = service.update_item_quantity(db, cart, item_id, payload.quantity)
    return service.get_cart_detail(db, cart, customer_id=_customer_id(customer))


@router.delete("/items/{item_id}", response_model=CartOut)
def remove_item(
    item_id: str,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> CartOut:
    cart = service.remove_item(db, cart, item_id)
    return service.get_cart_detail(db, cart, customer_id=_customer_id(customer))


@router.post("/coupon", response_model=CartOut)
def apply_coupon(
    payload: ApplyCouponIn,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> CartOut:
    return service.apply_coupon(db, cart, code=payload.code, customer_id=_customer_id(customer))


@router.delete("/coupon", response_model=CartOut)
def remove_coupon(cart: Cart = Depends(get_current_cart), db: Session = Depends(get_db)) -> CartOut:
    return service.remove_coupon(db, cart)


@router.get("/validate-stock", response_model=StockValidationOut)
def validate_stock(cart: Cart = Depends(get_current_cart), db: Session = Depends(get_db)) -> StockValidationOut:
    """STK-2 — called by the frontend before advancing past the cart page,
    so the shopper is warned before payment, never after."""
    warnings = service.validate_stock_before_checkout(db, cart)
    return StockValidationOut(ok=not warnings, warnings=warnings)


@router.post("/checkout/quote", response_model=CheckoutQuoteOut)
def checkout_quote(
    payload: CheckoutQuoteIn,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> CheckoutQuoteOut:
    """Module 2.4 Step 4 / WP05-T29 — the shopper's final review, entirely
    recomputed server-side from the DB (never from client-sent totals)."""
    return compute_checkout_quote(db, cart, customer_id=_customer_id(customer), payload=payload)
