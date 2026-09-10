from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.cart.checkout_schemas import InlineAddressIn
from app.modules.orders.models import OrderStatus
from app.modules.payments.models import PaymentType


class PlaceOrderIn(BaseModel):
    address_id: str | None = None
    address: InlineAddressIn | None = None
    delivery_method: Literal["cod", "prepaid"]
    guest_phone: str | None = Field(default=None, description="Required when placing as a guest")


class AdminStatusUpdateIn(BaseModel):
    status: OrderStatus
    note: str | None = None


class CourierAssignIn(BaseModel):
    courier_partner: str
    tracking_number: str | None = None
    awb_number: str | None = None


class OrderItemOut(BaseModel):
    id: str
    variant_id: str
    product_name: str
    size: str
    color: str
    quantity: int
    price_at_purchase: float
    line_total: float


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
    items: list[OrderItemOut]
    status_history: list[OrderStatusLogOut]
    created_at: datetime
    payment_type: PaymentType | None = None
    razorpay_order_id: str | None = None
    razorpay_key_id: str | None = None
    courier_partner: str | None = None
    tracking_number: str | None = None
    awb_number: str | None = None
