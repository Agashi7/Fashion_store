from pydantic import BaseModel, Field


class AddItemIn(BaseModel):
    variant_id: str
    quantity: int = Field(default=1, ge=1)


class UpdateItemIn(BaseModel):
    quantity: int = Field(..., ge=1)


class ApplyCouponIn(BaseModel):
    code: str


class CartItemOut(BaseModel):
    id: str
    variant_id: str
    product_id: str
    product_name: str
    product_slug: str
    size: str
    color: str
    unit_price: float
    quantity: int
    line_total: float
    available_stock: int
    stock_warning: str | None = None
    # F16 — the cart page's line-item thumbnail; None when the product
    # has no images yet, same "no photos" degradation the PDP already
    # handles rather than a broken image.
    image_url: str | None = None


class CartOut(BaseModel):
    id: str
    guest_session_token: str | None
    items: list[CartItemOut]
    subtotal: float
    coupon_code: str | None
    coupon_discount: float
    coupon_invalid_reason: str | None = None
    has_stock_warnings: bool


class StockValidationOut(BaseModel):
    ok: bool
    warnings: list[str]
