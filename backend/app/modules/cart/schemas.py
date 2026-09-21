from pydantic import BaseModel, Field


class AddItemIn(BaseModel):
    variant_id: str
    # `le` — a pentest pass found `UpdateItemIn.quantity` had no upper
    # bound at all and overflowed `cart_items.quantity` (a Postgres
    # int4) into a raw 500; `AddItemIn` was never exploitable the same
    # way (`add_item` already caps to stock before the value reaches
    # the DB) but gets the same bound for consistency between the two
    # "how many of this" inputs. 999 is far beyond any real single-line
    # purchase.
    quantity: int = Field(default=1, ge=1, le=999)


class UpdateItemIn(BaseModel):
    quantity: int = Field(..., ge=1, le=999)


class ApplyCouponIn(BaseModel):
    # `max_length` mirrors `carts.coupon_code`'s column width
    # (models.py) — without it, a 5000-char code bypassed Pydantic and
    # crashed `POST /cart/coupon` with a raw 500 at the DB's own length
    # constraint instead of a clean 422.
    code: str = Field(..., max_length=50)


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
