from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.products.models import OutOfStockBehavior

# --- Categories -----------------------------------------------------------


class CategoryCreateIn(BaseModel):
    # `max_length` mirrors the DB column widths in models.py — without
    # it, a value longer than the column raises a raw DB error the
    # router doesn't catch, surfacing as an opaque 500 instead of a
    # clean 422 naming the actual problem.
    name: str = Field(..., max_length=200)
    name_ta: str | None = Field(None, max_length=200)
    slug: str = Field(..., max_length=220)
    parent_id: str | None = None
    description: str | None = None
    description_ta: str | None = None
    banner_image_url: str | None = Field(None, max_length=500)
    meta_title: str | None = Field(None, max_length=200)
    meta_description: str | None = Field(None, max_length=300)
    sort_order: int = 0
    is_active: bool = True


class CategoryUpdateIn(BaseModel):
    name: str | None = Field(None, max_length=200)
    name_ta: str | None = Field(None, max_length=200)
    slug: str | None = Field(None, max_length=220)
    parent_id: str | None = None
    description: str | None = None
    description_ta: str | None = None
    banner_image_url: str | None = Field(None, max_length=500)
    meta_title: str | None = Field(None, max_length=200)
    meta_description: str | None = Field(None, max_length=300)
    sort_order: int | None = None
    is_active: bool | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    name_ta: str | None = None
    slug: str
    parent_id: str | None
    banner_image_url: str | None
    description: str | None
    description_ta: str | None = None
    meta_title: str | None
    meta_description: str | None
    sort_order: int
    is_active: bool


class CategoryTreeNode(CategoryOut):
    children: list["CategoryTreeNode"] = Field(default_factory=list)


# --- Variants / Images ------------------------------------------------------


class VariantIn(BaseModel):
    size: str = Field(..., max_length=20)
    color: str = Field(..., max_length=50)
    sku: str = Field(..., max_length=64)
    barcode: str | None = Field(None, max_length=64)
    # `gt=0`: a variant's price is what a shopper is actually charged
    # (see Product.base_price's own comment on that split) — zero or
    # negative isn't a real price, it's a coupon-sized discount smuggled
    # into the catalog itself, and a negative line item silently reduces
    # the total of whatever real items share a cart with it.
    price: float = Field(..., gt=0)
    stock_qty: int = Field(0, ge=0)
    out_of_stock_behavior: OutOfStockBehavior = OutOfStockBehavior.AUTO_HIDE
    is_active: bool = True


class VariantUpdateIn(BaseModel):
    size: str | None = Field(None, max_length=20)
    color: str | None = Field(None, max_length=50)
    price: float | None = Field(None, gt=0)
    # No `stock_qty` field here on purpose. A pentest pass found this
    # endpoint let stock be set to an arbitrary number with no reason
    # recorded and no before/after audit trail — unlike
    # `POST /variants/{id}/adjust-stock`, which requires a `reason`, logs
    # the before/after count, and is the one place stock changes are
    # meant to happen (Module 9.4's own manual-reconciliation workflow;
    # see stock.py's docstring). `stock_qty` in a PATCH body here is
    # simply ignored (pydantic's default extra="ignore"), the same way
    # `marketing_consent` is ignored on the customer profile PATCH.
    out_of_stock_behavior: OutOfStockBehavior | None = None
    is_active: bool | None = None


class VariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    size: str
    color: str
    sku: str
    barcode: str | None
    price: float
    stock_qty: int
    out_of_stock_behavior: OutOfStockBehavior
    is_active: bool
    in_stock: bool
    low_stock_message: str | None = None


class ImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    url: str
    is_primary: bool
    sort_order: int


# --- Products ---------------------------------------------------------------


class ProductCreateIn(BaseModel):
    name: str = Field(..., max_length=300)
    name_ta: str | None = Field(None, max_length=300)
    slug: str = Field(..., max_length=330)
    description: str | None = None
    description_ta: str | None = None
    category_id: str
    secondary_category_ids: list[str] = Field(default_factory=list)
    # `gt=0` — see VariantIn.price for why zero/negative isn't a real
    # price. base_price is the reference/MRP a variant's own price
    # discounts against, so the same reasoning applies here too.
    base_price: float = Field(..., gt=0)
    fabric: str | None = Field(None, max_length=200)
    tags: str | None = Field(None, max_length=500)
    size_chart_cm_json: str | None = None
    size_chart_in_json: str | None = None
    care_instructions: str | None = None
    meta_title: str | None = Field(None, max_length=200)
    meta_description: str | None = Field(None, max_length=300)
    low_stock_threshold: int = Field(5, ge=0)
    is_active: bool = True
    variants: list[VariantIn] = Field(default_factory=list)


class ProductUpdateIn(BaseModel):
    name: str | None = Field(None, max_length=300)
    name_ta: str | None = Field(None, max_length=300)
    slug: str | None = Field(None, max_length=330)
    description: str | None = None
    description_ta: str | None = None
    category_id: str | None = None
    secondary_category_ids: list[str] | None = None
    base_price: float | None = Field(None, gt=0)
    fabric: str | None = Field(None, max_length=200)
    tags: str | None = Field(None, max_length=500)
    size_chart_cm_json: str | None = None
    size_chart_in_json: str | None = None
    care_instructions: str | None = None
    meta_title: str | None = Field(None, max_length=200)
    meta_description: str | None = Field(None, max_length=300)
    low_stock_threshold: int | None = Field(None, ge=0)
    is_active: bool | None = None


class ProductListItemOut(BaseModel):
    id: str
    name: str
    slug: str
    category_id: str
    base_price: float
    min_price: float
    max_discount_percent: float
    primary_image_url: str | None
    in_stock: bool
    # F15 — the PLP card needs *a* variant to act on for a wishlist toggle
    # (module 1.8's wishlist entries are keyed to a variant, not a
    # product), and this list response otherwise carries no variant IDs
    # at all. Rather than have the card guess or fetch the full PDP just
    # to find one, the same "first in-stock, else first" pick the PDP
    # itself defaults to (PurchasePanel.tsx) is made once, server-side.
    # Null only for a product with no variants at all.
    default_variant_id: str | None = None


class FacetValueOut(BaseModel):
    value: str
    count: int


class ProductFacetsOut(BaseModel):
    """F15 — real distinct fabric/colour values for the PLP sidebar, each
    with a real product count. Both are computed against the *other*
    currently-applied filters (category, price, size, stock, discount,
    and each other's own selection) so switching category or price still
    shows honest counts, the same way `list_products` itself filters —
    see service.get_product_facets."""

    fabrics: list[FacetValueOut]
    colors: list[FacetValueOut]


class ProductListOut(BaseModel):
    items: list[ProductListItemOut]
    total: int
    limit: int
    offset: int


class RelatedProductOut(BaseModel):
    id: str
    name: str
    slug: str
    min_price: float
    primary_image_url: str | None


class ProductDetailOut(BaseModel):
    id: str
    name: str
    slug: str
    description: str | None
    category_id: str
    base_price: float
    fabric: str | None
    size_chart_cm_json: str | None
    size_chart_in_json: str | None
    care_instructions: str | None
    meta_title: str | None
    meta_description: str | None
    is_active: bool
    variants: list[VariantOut]
    images: list[ImageOut]
    related_products: list[RelatedProductOut]
    estimated_delivery_days: int | None = None


class ProductAdminOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    category_id: str
    base_price: float
    fabric: str | None
    meta_title: str | None
    meta_description: str | None
    is_active: bool
    low_stock_threshold: int
    created_at: datetime
    variants: list[VariantOut]
    images: list[ImageOut]


class ProductAdminListOut(BaseModel):
    """F24 (admin Catalog redesign) — GET /products/admin already took
    real `limit`/`offset`, but returned a bare list with no way for a
    caller to know how many products exist beyond the current page (the
    frontend was silently capped at the default 50). Same
    items/total/limit/offset shape as CustomerAdminListOut."""

    items: list[ProductAdminOut]
    total: int
    limit: int
    offset: int


class SearchResultOut(BaseModel):
    query: str
    results: list[ProductListItemOut]
    suggested_categories: list[CategoryOut] = Field(default_factory=list)


class ImportSummaryOut(BaseModel):
    products_created: int
    products_updated: int
    variants_created: int
    variants_updated: int
    errors: list[str]


class AdjustStockIn(BaseModel):
    # A pentest pass found no bound on `delta` at all: a value large
    # enough to overflow the `stock_qty` Integer column raised a raw
    # psycopg2 "integer out of range" 500 instead of a clean 400 — and
    # `delta=0` (a no-op with a "reason" recorded for a change that never
    # happened) passed through untouched. Bounded well inside a real
    # shop's plausible stock range, and explicitly excludes 0.
    delta: int = Field(
        ..., ge=-100_000, le=100_000,
        description="Negative for a physical-shop sale, positive for a restock/correction — never 0",
    )
    # A pentest pass found an empty or whitespace-only reason was
    # silently accepted, defeating the whole point of this endpoint over
    # a bare stock_qty edit: a recorded-but-blank "reason" audits nothing.
    reason: str = Field(..., min_length=1)

    @field_validator("delta")
    @classmethod
    def _delta_must_not_be_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("delta must not be 0 — there is no stock change to record")
        return value

    @field_validator("reason")
    @classmethod
    def _reason_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("reason must not be blank")
        return stripped
