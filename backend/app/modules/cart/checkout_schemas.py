from pydantic import BaseModel, Field


class InlineAddressIn(BaseModel):
    """Used by guest checkout, which has no saved address book (Module 2.3)."""

    line1: str
    line2: str | None = None
    landmark: str | None = None
    city: str
    state: str
    pincode: str = Field(..., min_length=6, max_length=6)


class CheckoutQuoteIn(BaseModel):
    address_id: str | None = None
    address: InlineAddressIn | None = None
    # Optional, same field PlaceOrderIn already takes for guest checkout.
    # A pentest pass (F44) found a guest's coupon preview always skipped
    # the per-customer usage-limit check — real money was never at risk
    # (place_order re-validates under a lock before payment), but the
    # quote a guest sees right before "Place Order" could promise a
    # discount they'd already used up. Passing the phone they're about
    # to check out with lets that same check run here too — read-only,
    # never creates an account.
    guest_phone: str | None = Field(default=None, max_length=20)
    # F57 — how much wallet balance the shopper is asking to preview
    # applying to this order. Same clamp-and-never-trust posture as
    # place_order's own field of the same name: this is only a preview,
    # so it's clamped here too rather than echoed back as-is.
    wallet_amount: float = Field(default=0, ge=0)


class CheckoutQuoteOut(BaseModel):
    subtotal: float
    coupon_code: str | None
    coupon_discount: float
    coupon_invalid_reason: str | None = None
    taxable_amount: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    tax_type: str
    shipping_fee: float
    total: float
    # F57 — the shopper's current balance (0 for a guest with no phone
    # match / no prior wallet activity), how much of `wallet_amount`
    # above was actually clamped-and-applied, and what's left to pay
    # after that — `payable_total` is what a payment step (gateway or
    # COD) will actually be for; 0 means the order needs no payment step
    # at all.
    wallet_balance: float
    wallet_amount_applied: float
    payable_total: float
    serviceable: bool
    cod_eligible: bool
    standard_delivery_days: int | None
