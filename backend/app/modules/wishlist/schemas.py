from datetime import datetime

from pydantic import BaseModel, Field


class WishlistAddIn(BaseModel):
    variant_id: str
    # `None` (the default) means "leave this flag alone" — a pentest
    # pass found re-saving an already-wishlisted item without the flags
    # explicit (e.g. `{"variant_id": "..."}`) silently reset any
    # previously-on alert to off, since the old `bool = False` default
    # was indistinguishable from "the caller explicitly wants this off".
    # wishlist/service.py::add_to_wishlist only overwrites a flag when
    # the caller actually sent a value for it; omitted entirely, a new
    # row still defaults to off, same as before.
    notify_on_restock: bool | None = None
    notify_on_discount: bool | None = None


class WishlistItemOut(BaseModel):
    id: str
    variant_id: str
    product_id: str
    product_name: str
    product_slug: str
    size: str
    color: str
    price: float
    in_stock: bool
    notify_on_restock: bool
    notify_on_discount: bool
    created_at: datetime


class MoveToCartIn(BaseModel):
    quantity: int = Field(default=1, gt=0)
