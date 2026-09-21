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
    serviceable: bool
    cod_eligible: bool
    standard_delivery_days: int | None
