from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.modules.products.models import OutOfStockBehavior

# --- Categories -----------------------------------------------------------


class CategoryCreateIn(BaseModel):
    name: str
    name_ta: str | None = None
    slug: str
    parent_id: str | None = None
    description: str | None = None
    description_ta: str | None = None
    banner_image_url: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None
    sort_order: int = 0
    is_active: bool = True


class CategoryUpdateIn(BaseModel):
    name: str | None = None
    name_ta: str | None = None
    slug: str | None = None
    parent_id: str | None = None
    description: str | None = None
    description_ta: str | None = None
    banner_image_url: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    slug: str
    parent_id: str | None
    banner_image_url: str | None
    description: str | None
    meta_title: str | None
    meta_description: str | None
    sort_order: int
    is_active: bool


class CategoryTreeNode(CategoryOut):
    children: list["CategoryTreeNode"] = Field(default_factory=list)


# --- Variants / Images ------------------------------------------------------


class VariantIn(BaseModel):
    size: str
    color: str
    sku: str
    barcode: str | None = None
    price: float
    stock_qty: int = 0
    out_of_stock_behavior: OutOfStockBehavior = OutOfStockBehavior.AUTO_HIDE
    is_active: bool = True


class VariantUpdateIn(BaseModel):
    size: str | None = None
    color: str | None = None
    price: float | None = None
    stock_qty: int | None = None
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
    name: str
    name_ta: str | None = None
    slug: str
    description: str | None = None
    description_ta: str | None = None
    category_id: str
    secondary_category_ids: list[str] = Field(default_factory=list)
    base_price: float
    fabric: str | None = None
    tags: str | None = None
    size_chart_cm_json: str | None = None
    size_chart_in_json: str | None = None
    care_instructions: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None
    low_stock_threshold: int = 5
    is_active: bool = True
    variants: list[VariantIn] = Field(default_factory=list)


class ProductUpdateIn(BaseModel):
    name: str | None = None
    name_ta: str | None = None
    slug: str | None = None
    description: str | None = None
    description_ta: str | None = None
    category_id: str | None = None
    secondary_category_ids: list[str] | None = None
    base_price: float | None = None
    fabric: str | None = None
    tags: str | None = None
    size_chart_cm_json: str | None = None
    size_chart_in_json: str | None = None
    care_instructions: str | None = None
    meta_title: str | None = None
    meta_description: str | None = None
    low_stock_threshold: int | None = None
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
    delta: int = Field(..., description="Negative for a physical-shop sale, positive for a restock/correction")
    reason: str
