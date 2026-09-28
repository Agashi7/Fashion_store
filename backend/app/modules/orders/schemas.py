from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.modules.cart.checkout_schemas import InlineAddressIn
from app.modules.customers.schemas import AddressOut
from app.modules.orders.models import OrderStatus
from app.modules.payments.models import PaymentStatus, PaymentType


class PlaceOrderIn(BaseModel):
    address_id: str | None = None
    address: InlineAddressIn | None = None
    delivery_method: Literal["cod", "prepaid"]
    guest_phone: str | None = Field(default=None, description="Required when placing as a guest")
    # F57 — how much of the customer's wallet balance to redeem against
    # this order. Never trusted as-is: place_order clamps it to
    # min(this, the customer's actual balance, the order total) and the
    # wallet debit itself re-checks the real balance under a row lock
    # (wallet/service.py::post_wallet_entry) — same "server-side
    # recomputation only" posture checkout_schemas.py's own docstring
    # already states for every other number in this flow.
    wallet_amount: float = Field(default=0, ge=0)


class AdminStatusUpdateIn(BaseModel):
    status: OrderStatus
    note: str | None = None


class CourierAssignIn(BaseModel):
    # A pentest pass found none of these three had a max length — the
    # backing columns (orders.courier_partner/tracking_number/awb_number)
    # are all `varchar(100)`, so anything longer reached Postgres as a
    # raw, uncaught error instead of a clean validation one.
    # `courier_partner` also accepted whitespace-only text (`min_length=1`
    # is satisfied by a single space) — same fix, and same pattern, as
    # compliance/schemas.py::RejectDataRequestIn.reason.
    courier_partner: str = Field(..., min_length=1, max_length=100)
    tracking_number: str | None = Field(default=None, max_length=100)
    awb_number: str | None = Field(default=None, max_length=100)

    @field_validator("courier_partner")
    @classmethod
    def _reject_whitespace_only(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Courier partner cannot be empty")
        return stripped


class ManualOrderItemIn(BaseModel):
    variant_id: str
    quantity: int = Field(..., gt=0)


class ManualOrderCreateIn(BaseModel):
    """Module 11.2 — a phone/WhatsApp order staff key in on a customer's
    behalf. Identified by phone, same as guest checkout (IDN-1): a repeat
    phone number reuses that customer's existing row rather than creating
    a duplicate. No coupon field — out of scope for v1's manual-order flow
    (see orders/service.py::create_manual_order)."""

    customer_phone: str = Field(..., min_length=10, max_length=20)
    customer_name: str | None = Field(default=None, description="Only used if this phone number is new")
    address_id: str | None = None
    address: InlineAddressIn | None = None
    delivery_method: Literal["cod", "prepaid"]
    items: list[ManualOrderItemIn] = Field(..., min_length=1)


class OrderItemOut(BaseModel):
    id: str
    variant_id: str
    product_name: str
    size: str
    color: str
    quantity: int
    price_at_purchase: float
    line_total: float
    # F23 — the admin Orders redesign's real per-line-item product
    # thumbnail. Same "primary image, else first image, else none" pick
    # already used by the storefront (products/service.py, cart/service.py).
    product_image_url: str | None = None


class OrderStatusLogOut(BaseModel):
    status: OrderStatus
    note: str | None
    changed_at: datetime
    changed_by_staff_id: str | None


class OrderOut(BaseModel):
    id: str
    status: OrderStatus
    subtotal: float
    discount: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    tax_type: str
    total: float
    coupon_code: str | None
    # F57 — how much of `total` this order's wallet redemption covered;
    # `total - wallet_amount_used` is what's actually payable via
    # gateway/COD (0 means fully covered — no payment step follows).
    wallet_amount_used: float = 0
    items: list[OrderItemOut]
    status_history: list[OrderStatusLogOut]
    created_at: datetime
    payment_type: PaymentType | None = None
    # F23 — the admin Orders redesign's real Payment Status column: the
    # actual Payment row's status (pending/authorized/paid/failed/
    # refunded/partially_refunded), not the mockup's flattened "Complete
    # vs Cash On Delivery" — a COD order genuinely is unpaid until
    # reconciled, and that's real, useful information to keep.
    payment_status: PaymentStatus | None = None
    razorpay_order_id: str | None = None
    razorpay_key_id: str | None = None
    courier_partner: str | None = None
    tracking_number: str | None = None
    awb_number: str | None = None
    # Added for F6 (admin fulfillment): the shared customer/admin OrderOut
    # previously carried no way to know who an order is for or where it
    # ships — orders/documents.py's PDF templates use the same
    # get_customer_display_name/get_display_address service helpers
    # internally, but nothing surfaced them over the JSON API. Harmless to
    # a shopper viewing their own order (it's their own name/phone/
    # address), and required for the admin fulfillment queue to be usable
    # at all.
    customer_name: str
    customer_phone: str | None = None
    shipping_address: AddressOut
