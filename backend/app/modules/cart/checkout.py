"""Checkout quote — Reconciled Spec Module 2.4 step 4 / WP05-T29.

The single done-when that matters here: "Server-side recomputation only;
client totals never trusted." Every number in `CheckoutQuoteOut` is
recomputed from the DB on every call — subtotal from live variant prices,
discount from `coupons.service.validate_coupon`, tax from
`settings.tax.compute_tax` — nothing here reads a total the client sent.
"""
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from sqlalchemy import select

from app.modules.cart.checkout_schemas import CheckoutQuoteIn, CheckoutQuoteOut
from app.modules.cart.models import Cart
from app.modules.cart.service import get_cart_detail
from app.modules.customers.models import Address, Customer
from app.modules.customers.service import normalize_phone
from app.modules.settings.service import check_serviceability, get_or_create_settings
from app.modules.settings.tax import compute_tax


def _lookup_wallet_balance(db: Session, *, customer_id: str | None, guest_phone: str | None) -> Decimal:
    """Read-only — never creates a customer row, unlike
    get_or_create_guest_customer. A guest previewing a quote before
    they've placed a single order has no wallet history and no row to
    find; that's balance 0, not an error."""
    if customer_id is not None:
        customer = db.get(Customer, customer_id)
    elif guest_phone:
        customer = db.execute(
            select(Customer).where(Customer.phone == normalize_phone(guest_phone))
        ).scalar_one_or_none()
    else:
        customer = None
    return Decimal(str(customer.wallet_balance)) if customer is not None else Decimal("0")


def _resolve_shipping_state_and_pincode(
    db: Session, *, customer_id: str | None, payload: CheckoutQuoteIn
) -> tuple[str, str]:
    if payload.address_id:
        if customer_id is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "address_id requires a logged-in account")
        address = db.get(Address, payload.address_id)
        if address is None or address.customer_id != customer_id:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Address not found")
        return address.state, address.pincode
    if payload.address:
        return payload.address.state, payload.address.pincode
    raise HTTPException(status.HTTP_400_BAD_REQUEST, "Provide either address_id or an inline address")


def compute_checkout_quote(
    db: Session, cart: Cart, *, customer_id: str | None, payload: CheckoutQuoteIn
) -> CheckoutQuoteOut:
    shipping_state, pincode = _resolve_shipping_state_and_pincode(db, customer_id=customer_id, payload=payload)

    # Module 2.6 / COD-3 — re-checked here even though Step 1 already
    # checked it: the client's word that a pincode was serviceable a few
    # screens ago is never trusted at the point money actually moves.
    serviceability = check_serviceability(db, pincode)
    if not serviceability.serviceable:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, serviceability.message or "This pincode is not serviceable")

    cart_detail = get_cart_detail(db, cart, customer_id=customer_id, guest_phone=payload.guest_phone)
    if not cart_detail.items:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cart is empty")
    if cart_detail.has_stock_warnings:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Some items in your cart are no longer available in the requested quantity")

    settings_row = get_or_create_settings(db)
    taxable_amount = Decimal(str(cart_detail.subtotal)) - Decimal(str(cart_detail.coupon_discount))
    if taxable_amount < 0:
        taxable_amount = Decimal("0")

    tax = compute_tax(
        taxable_amount=taxable_amount,
        home_state=settings_row.home_state,
        shipping_state=shipping_state,
        rate_percent=settings_row.default_tax_rate_percent,
    )

    shipping_fee = Decimal("0")  # v1 assumption: free shipping storewide — no fee schedule specified anywhere
    total = taxable_amount + tax.total_tax + shipping_fee

    # Module 2.7 preview — a cap on the *order* value, and the pincode's own
    # cod_enabled flag; the authoritative gate is WP06-T31, applied again
    # at order placement, never trusted from this quote. Deliberately
    # checked against the pre-wallet `total`, same as place_order's own
    # _check_cod_eligibility — COD eligibility is about the order's size,
    # not how much of it the shopper happens to be paying with their own
    # wallet balance.
    cod_eligible = serviceability.cod_enabled and (
        settings_row.cod_max_order_value is None or total <= Decimal(str(settings_row.cod_max_order_value))
    )

    # F57 — clamp-and-never-trust, same reasoning as every other number
    # in this quote: the requested amount is capped to what the shopper
    # actually has and what the order actually needs.
    wallet_balance = _lookup_wallet_balance(db, customer_id=customer_id, guest_phone=payload.guest_phone)
    wallet_amount_applied = min(Decimal(str(payload.wallet_amount)), wallet_balance, total)
    if wallet_amount_applied < 0:
        wallet_amount_applied = Decimal("0")
    payable_total = total - wallet_amount_applied

    return CheckoutQuoteOut(
        subtotal=cart_detail.subtotal,
        coupon_code=cart_detail.coupon_code if cart_detail.coupon_discount else None,
        coupon_discount=cart_detail.coupon_discount,
        coupon_invalid_reason=cart_detail.coupon_invalid_reason,
        taxable_amount=float(taxable_amount),
        cgst_amount=float(tax.cgst_amount),
        sgst_amount=float(tax.sgst_amount),
        igst_amount=float(tax.igst_amount),
        tax_type=tax.tax_type,
        shipping_fee=float(shipping_fee),
        total=float(total),
        wallet_balance=float(wallet_balance),
        wallet_amount_applied=float(wallet_amount_applied),
        payable_total=float(payable_total),
        serviceable=True,
        cod_eligible=cod_eligible,
        standard_delivery_days=serviceability.standard_delivery_days,
    )
