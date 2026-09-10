from datetime import datetime

from pydantic import BaseModel, Field


class WishlistAddIn(BaseModel):
    variant_id: str
    notify_on_restock: bool = False
    notify_on_discount: bool = False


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
