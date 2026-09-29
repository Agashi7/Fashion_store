"""Catalog service layer: categories, products/variants/images, the PLP
(listing), the PDP (detail), and search+autocomplete.

Ref: Master Plan WP04-T15..T21.
"""
import enum
import hashlib
import json
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.cache import (
    LISTING_CACHE_TTL_SECONDS,
    bump_products_cache_version,
    cache_get_json,
    cache_set_json,
    get_products_cache_version,
)
from app.core.i18n import Language, localized
from app.modules.products.models import Category, Product, ProductImage, ProductVariant
from app.modules.products.schemas import (
    CategoryCreateIn,
    CategoryOut,
    CategoryUpdateIn,
    FacetValueOut,
    ImageOut,
    ProductAdminOut,
    ProductCreateIn,
    ProductDetailOut,
    ProductFacetsOut,
    ProductListItemOut,
    ProductUpdateIn,
    RelatedProductOut,
    SearchResultOut,
    VariantIn,
    VariantOut,
    VariantUpdateIn,
)

# --- Categories --------------------------------------------------------


def create_category(db: Session, payload: CategoryCreateIn) -> Category:
    if db.execute(select(Category).where(Category.slug == payload.slug)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "A category with this slug already exists")
    category = Category(**payload.model_dump())
    db.add(category)
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(category)
    return category


def _assert_no_parent_cycle(db: Session, category: Category, new_parent_id: str | None) -> None:
    """A category may not become its own ancestor (F37).

    `parent_id` is a plain self-FK with no DB-level guard, so pointing a
    category at itself — or at one of its own descendants — detaches that
    whole branch: the rows are no longer roots, and they are no longer
    reachable from any root either, so they vanish from the category tree
    with no way back. Worse, a cycle reachable from a root makes the
    recursive tree builder recurse until it blows the stack.
    """
    if new_parent_id is None:
        return
    if new_parent_id == category.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "A category cannot be its own parent")
    seen = {category.id}
    cursor = db.get(Category, new_parent_id)
    if cursor is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Parent category not found")
    while cursor is not None:
        if cursor.id in seen:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That parent would create a category cycle")
        seen.add(cursor.id)
        cursor = db.get(Category, cursor.parent_id) if cursor.parent_id else None


def update_category(db: Session, category_id: str, payload: CategoryUpdateIn) -> Category:
    category = db.get(Category, category_id)
    if category is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")
    data = payload.model_dump(exclude_unset=True)
    if "parent_id" in data:
        _assert_no_parent_cycle(db, category, data["parent_id"])
    for field, value in data.items():
        setattr(category, field, value)
    db.flush()  # RBAC-3
    db.refresh(category)
    bump_products_cache_version()  # a category rename/deactivation affects listings
    return category


def get_category_tree(db: Session) -> list[Category]:
    """Returns only root categories; each carries its `children` via the
    self-referencing relationship (Module 1.1 — sub-categories nest)."""
    stmt = select(Category).where(Category.parent_id.is_(None), Category.is_active.is_(True)).order_by(
        Category.sort_order
    )
    return list(db.execute(stmt).scalars().all())


def get_category_tree_admin(db: Session) -> list[Category]:
    """Same roots, without the `is_active` filter — staff need to see a
    disabled category to be able to re-enable it (F37)."""
    stmt = select(Category).where(Category.parent_id.is_(None)).order_by(Category.sort_order)
    return list(db.execute(stmt).scalars().all())


# --- Products: CRUD ------------------------------------------------------


def _apply_secondary_categories(db: Session, product: Product, category_ids: list[str]) -> None:
    if not category_ids:
        product.secondary_categories = []
        return
    categories = list(db.execute(select(Category).where(Category.id.in_(category_ids))).scalars().all())
    if len(categories) != len(set(category_ids)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "One or more secondary category IDs are invalid")
    product.secondary_categories = categories


def create_product(db: Session, payload: ProductCreateIn) -> Product:
    if db.execute(select(Product).where(Product.slug == payload.slug)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "A product with this slug already exists")
    if db.get(Category, payload.category_id) is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "category_id does not exist")

    data = payload.model_dump(exclude={"secondary_category_ids", "variants"})
    product = Product(**data)
    db.add(product)
    db.flush()

    _apply_secondary_categories(db, product, payload.secondary_category_ids)
    for variant_in in payload.variants:
        _add_variant(db, product, variant_in)

    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(product)
    bump_products_cache_version()
    return product


def update_product(db: Session, product_id: str, payload: ProductUpdateIn) -> Product:
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")

    data = payload.model_dump(exclude_unset=True, exclude={"secondary_category_ids"})
    for field, value in data.items():
        setattr(product, field, value)
    if payload.secondary_category_ids is not None:
        _apply_secondary_categories(db, product, payload.secondary_category_ids)

    db.flush()  # RBAC-3
    db.refresh(product)
    bump_products_cache_version()  # WP04-T18 done-when: cache invalidates on product update
    return product


def admin_list_products(
    db: Session,
    *,
    category_id: str | None = None,
    is_active: bool | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Product], int]:
    """F7 (admin catalog UI) — deliberately separate from `list_products`
    above: that one is the public PLP query, hardcoded to
    `is_active.is_(True)` and cache-backed, so staff could never see (and
    therefore never re-activate) a deactivated product through it.

    F24 — also returns a real total count (same subquery-count pattern as
    customers/service.py::list_customers_admin), so a caller paginating
    the admin Catalog page can show "N products" without guessing."""
    stmt = select(Product)
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)
    if q:
        stmt = stmt.where(Product.name.ilike(f"%{q}%"))
    total = db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one()
    stmt = (
        stmt.options(selectinload(Product.variants), selectinload(Product.images))
        .order_by(Product.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    products = list(db.execute(stmt).scalars().unique().all())
    return products, total


def get_product_or_404(db: Session, product_id: str) -> Product:
    stmt = (
        select(Product)
        .options(selectinload(Product.variants), selectinload(Product.images))
        .where(Product.id == product_id)
    )
    product = db.execute(stmt).scalar_one_or_none()
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


def _add_variant(db: Session, product: Product, payload: VariantIn) -> ProductVariant:
    if db.execute(select(ProductVariant).where(ProductVariant.sku == payload.sku)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, f"SKU '{payload.sku}' is already in use")
    variant = ProductVariant(product_id=product.id, **payload.model_dump())
    db.add(variant)
    db.flush()
    return variant


def add_variant(db: Session, product_id: str, payload: VariantIn) -> ProductVariant:
    product = get_product_or_404(db, product_id)
    variant = _add_variant(db, product, payload)
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(variant)
    bump_products_cache_version()
    return variant


def update_variant(db: Session, variant_id: str, payload: VariantUpdateIn) -> ProductVariant:
    """A pentest pass found this used to fire the wishlist price-drop
    alert itself, before the caller's own `db.commit()` (RBAC-3: this
    function only flushes) — a rollback after this point meant a
    shopper got told about a price that was never actually saved, and
    the alert's own Redis cooldown key would then suppress the real
    alert once the price genuinely did drop later. The caller now fires
    it after its own commit — see products/router.py::update_variant."""
    variant = db.get(ProductVariant, variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(variant, field, value)
    db.flush()  # RBAC-3
    db.refresh(variant)
    bump_products_cache_version()
    return variant


def add_image(db: Session, product_id: str, *, url: str, is_primary: bool = False) -> ProductImage:
    product = get_product_or_404(db, product_id)
    if is_primary:
        for existing in product.images:
            existing.is_primary = False
    image = ProductImage(
        product_id=product.id, url=url, is_primary=is_primary, sort_order=len(product.images)
    )
    db.add(image)
    db.flush()  # RBAC-3
    db.refresh(image)
    bump_products_cache_version()
    return image


def delete_image(db: Session, product_id: str, image_id: str) -> dict:
    """Removes one product image row (the hosted file itself is left in
    Cloudinary — only the reference is dropped). If the deleted image was
    the primary, the next image by sort order is promoted so a product
    with photos never ends up with none marked primary."""
    product = get_product_or_404(db, product_id)
    image = next((img for img in product.images if img.id == image_id), None)
    if image is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Image not found")
    snapshot = {"url": image.url, "is_primary": image.is_primary}
    was_primary = image.is_primary
    db.delete(image)
    db.flush()
    db.refresh(product)
    if was_primary and product.images:
        promoted = min(product.images, key=lambda img: img.sort_order)
        promoted.is_primary = True
        db.flush()
    bump_products_cache_version()
    return snapshot


# --- Variant/product presentation helpers -------------------------------


def variant_out(variant: ProductVariant, low_stock_threshold: int) -> VariantOut:
    in_stock = variant.is_active and variant.stock_qty > 0
    low_stock_message = None
    if in_stock and variant.stock_qty <= low_stock_threshold:
        low_stock_message = f"Only {variant.stock_qty} left"
    return VariantOut(
        id=variant.id,
        size=variant.size,
        color=variant.color,
        sku=variant.sku,
        barcode=variant.barcode,
        price=float(variant.price),
        stock_qty=variant.stock_qty,
        out_of_stock_behavior=variant.out_of_stock_behavior,
        is_active=variant.is_active,
        in_stock=in_stock,
        low_stock_message=low_stock_message,
    )


def to_admin_out(product: Product) -> ProductAdminOut:
    """Builds the admin response by hand rather than letting pydantic's
    `from_attributes` walk the ORM tree: `VariantOut.in_stock` /
    `low_stock_message` are computed, not real columns, so automatic
    attribute-based validation of a raw `ProductVariant` would fail on
    those fields."""
    return ProductAdminOut(
        id=product.id,
        name=product.name,
        slug=product.slug,
        category_id=product.category_id,
        base_price=float(product.base_price),
        fabric=product.fabric,
        meta_title=product.meta_title,
        meta_description=product.meta_description,
        is_active=product.is_active,
        low_stock_threshold=product.low_stock_threshold,
        created_at=product.created_at,
        variants=[variant_out(v, product.low_stock_threshold) for v in product.variants],
        images=[ImageOut.model_validate(img) for img in product.images],
    )


def _visible_variants(product: Product) -> list[ProductVariant]:
    """Module 1.2 (STK-5): an out-of-stock variant is disabled
    individually, never the whole product. A variant configured to
    `auto_hide` disappears from the list entirely once its stock hits
    zero; a `notify_me` variant stays visible, shown as out of stock."""
    visible = []
    for v in product.variants:
        if not v.is_active:
            continue
        if v.stock_qty <= 0 and v.out_of_stock_behavior.value == "auto_hide":
            continue
        visible.append(v)
    return visible


def _min_price(product: Product) -> float:
    prices = [float(v.price) for v in product.variants if v.is_active]
    return min(prices) if prices else float(product.base_price)


def _max_discount_percent(product: Product) -> float:
    base = float(product.base_price)
    if base <= 0:
        return 0.0
    discounts = [
        (base - float(v.price)) / base * 100
        for v in product.variants
        if v.is_active and float(v.price) < base
    ]
    return max(discounts) if discounts else 0.0


def _primary_image_url(product: Product) -> str | None:
    for image in product.images:
        if image.is_primary:
            return image.url
    return product.images[0].url if product.images else None


def _default_variant_id(product: Product) -> str | None:
    """F15 — the same pick PurchasePanel.tsx makes client-side on the PDP
    (`variants.find(v => v.in_stock) ?? variants[0]`), computed here so a
    listing card has a real variant to wishlist without fetching the full
    PDP. Drawn from `_visible_variants` so it never lands on a variant the
    PDP itself would hide (an auto-hide variant at zero stock). None only
    for a product with no visible variants at all."""
    visible = _visible_variants(product)
    if not visible:
        return None
    in_stock = next((v for v in visible if v.stock_qty > 0), None)
    return (in_stock or visible[0]).id


def _list_item_out(product: Product) -> ProductListItemOut:
    return ProductListItemOut(
        id=product.id,
        name=product.name,
        slug=product.slug,
        category_id=product.category_id,
        base_price=float(product.base_price),
        min_price=_min_price(product),
        max_discount_percent=round(_max_discount_percent(product), 2),
        primary_image_url=_primary_image_url(product),
        in_stock=any(v.is_active and v.stock_qty > 0 for v in product.variants),
        default_variant_id=_default_variant_id(product),
    )


# --- PLP (listing) -------------------------------------------------------


class SortOption(str, enum.Enum):
    PRICE_ASC = "price_asc"
    PRICE_DESC = "price_desc"
    NEWEST = "newest"
    POPULARITY = "popularity"
    DISCOUNT_DESC = "discount_desc"


@dataclass
class ListingFilters:
    category_id: str | None = None
    size: str | None = None
    color: str | None = None
    fabric: str | None = None
    min_price: float | None = None
    max_price: float | None = None
    in_stock_only: bool = False
    on_discount_only: bool = False
    sort: SortOption = SortOption.NEWEST
    limit: int = 24
    offset: int = 0


def _cache_key(filters: ListingFilters) -> str:
    payload = json.dumps(filters.__dict__, sort_keys=True, default=str)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    return f"plp:v{get_products_cache_version()}:{digest}"


def list_products(db: Session, filters: ListingFilters) -> tuple[list[ProductListItemOut], int]:
    cache_key = _cache_key(filters)
    cached = cache_get_json(cache_key)
    if cached is not None:
        return [ProductListItemOut(**item) for item in cached["items"]], cached["total"]

    stmt = select(Product).where(Product.is_active.is_(True))
    if filters.category_id:
        stmt = stmt.where(Product.category_id == filters.category_id)
    if filters.fabric:
        stmt = stmt.where(Product.fabric == filters.fabric)
    if filters.min_price is not None:
        stmt = stmt.where(Product.base_price >= filters.min_price)
    if filters.max_price is not None:
        stmt = stmt.where(Product.base_price <= filters.max_price)

    if filters.size or filters.color or filters.in_stock_only:
        variant_conditions = [ProductVariant.product_id == Product.id, ProductVariant.is_active.is_(True)]
        if filters.size:
            variant_conditions.append(ProductVariant.size == filters.size)
        if filters.color:
            variant_conditions.append(ProductVariant.color == filters.color)
        if filters.in_stock_only:
            variant_conditions.append(ProductVariant.stock_qty > 0)
        stmt = stmt.where(exists().where(*variant_conditions))

    if filters.sort == SortOption.NEWEST or filters.sort == SortOption.POPULARITY:
        # Popularity (views/sales) has no tracking source until orders
        # exist (WP06) — falls back to newest rather than inventing a
        # counter with nothing real behind it. Revisit once order_items
        # is available.
        stmt = stmt.order_by(Product.created_at.desc())
    elif filters.sort == SortOption.PRICE_ASC:
        min_price_subq = (
            select(func.min(ProductVariant.price))
            .where(ProductVariant.product_id == Product.id, ProductVariant.is_active.is_(True))
            .correlate(Product)
            .scalar_subquery()
        )
        stmt = stmt.order_by(func.coalesce(min_price_subq, Product.base_price).asc())
    elif filters.sort == SortOption.PRICE_DESC:
        min_price_subq = (
            select(func.min(ProductVariant.price))
            .where(ProductVariant.product_id == Product.id, ProductVariant.is_active.is_(True))
            .correlate(Product)
            .scalar_subquery()
        )
        stmt = stmt.order_by(func.coalesce(min_price_subq, Product.base_price).desc())

    stmt = stmt.options(selectinload(Product.variants), selectinload(Product.images))

    all_matches = list(db.execute(stmt).scalars().unique().all())

    if filters.on_discount_only:
        all_matches = [p for p in all_matches if _max_discount_percent(p) > 0]

    if filters.sort == SortOption.DISCOUNT_DESC:
        all_matches.sort(key=_max_discount_percent, reverse=True)

    total = len(all_matches)
    page = all_matches[filters.offset : filters.offset + filters.limit]
    items = [_list_item_out(p) for p in page]

    cache_set_json(
        cache_key,
        {"items": [item.model_dump() for item in items], "total": total},
        ttl_seconds=LISTING_CACHE_TTL_SECONDS,
    )
    return items, total


def _facet_matches(db: Session, filters: ListingFilters, *, exclude_fabric: bool = False, exclude_color: bool = False) -> list[Product]:
    """The same active/category/price/size/stock filtering `list_products`
    applies, but with one of fabric or color left out — a facet's own
    counts must reflect what's available regardless of which value of
    *that* facet is currently selected (the standard faceted-search
    pattern), while still narrowing by everything else selected."""
    stmt = select(Product).where(Product.is_active.is_(True))
    if filters.category_id:
        stmt = stmt.where(Product.category_id == filters.category_id)
    if filters.fabric and not exclude_fabric:
        stmt = stmt.where(Product.fabric == filters.fabric)
    if filters.min_price is not None:
        stmt = stmt.where(Product.base_price >= filters.min_price)
    if filters.max_price is not None:
        stmt = stmt.where(Product.base_price <= filters.max_price)

    color = None if exclude_color else filters.color
    if filters.size or color or filters.in_stock_only:
        variant_conditions = [ProductVariant.product_id == Product.id, ProductVariant.is_active.is_(True)]
        if filters.size:
            variant_conditions.append(ProductVariant.size == filters.size)
        if color:
            variant_conditions.append(ProductVariant.color == color)
        if filters.in_stock_only:
            variant_conditions.append(ProductVariant.stock_qty > 0)
        stmt = stmt.where(exists().where(*variant_conditions))

    stmt = stmt.options(selectinload(Product.variants))
    matches = list(db.execute(stmt).scalars().unique().all())
    if filters.on_discount_only:
        matches = [p for p in matches if _max_discount_percent(p) > 0]
    return matches


def get_product_facets(db: Session, filters: ListingFilters) -> ProductFacetsOut:
    """F15 — real distinct fabric/colour values for the PLP sidebar, each
    with a real product count, rather than a checkbox list guessing at
    what exists. Fabric is a product-level field; colour lives on
    variants, so its count is the number of distinct *products* carrying
    at least one active variant in that colour (matching a shopper
    filtering by colour, not by variant row)."""
    cache_key = "plp-facets:v" + str(get_products_cache_version()) + ":" + hashlib.sha256(
        json.dumps(filters.__dict__, sort_keys=True, default=str).encode()
    ).hexdigest()
    cached = cache_get_json(cache_key)
    if cached is not None:
        return ProductFacetsOut(**cached)

    fabric_counts: dict[str, int] = {}
    for product in _facet_matches(db, filters, exclude_fabric=True):
        if product.fabric:
            fabric_counts[product.fabric] = fabric_counts.get(product.fabric, 0) + 1

    color_counts: dict[str, int] = {}
    for product in _facet_matches(db, filters, exclude_color=True):
        for color in {v.color for v in product.variants if v.is_active}:
            color_counts[color] = color_counts.get(color, 0) + 1

    result = ProductFacetsOut(
        fabrics=[FacetValueOut(value=k, count=v) for k, v in sorted(fabric_counts.items())],
        colors=[FacetValueOut(value=k, count=v) for k, v in sorted(color_counts.items())],
    )
    cache_set_json(cache_key, result.model_dump(), ttl_seconds=LISTING_CACHE_TTL_SECONDS)
    return result


# --- PDP (detail) ----------------------------------------------------------


def get_product_detail(db: Session, slug: str, *, estimated_delivery_days: int | None = None) -> ProductDetailOut:
    stmt = (
        select(Product)
        .options(selectinload(Product.variants), selectinload(Product.images))
        .where(Product.slug == slug, Product.is_active.is_(True))
    )
    product = db.execute(stmt).scalar_one_or_none()
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")

    variants_out = [variant_out(v, product.low_stock_threshold) for v in _visible_variants(product)]
    images_out = [ImageOut.model_validate(img) for img in product.images]

    # Module 1.7 — same category, similar price band, excluding
    # out-of-stock; not ML-driven in v1.
    min_price = _min_price(product)
    band_low, band_high = min_price * 0.7, min_price * 1.3
    related_stmt = (
        select(Product)
        .options(selectinload(Product.variants), selectinload(Product.images))
        .where(
            Product.category_id == product.category_id,
            Product.id != product.id,
            Product.is_active.is_(True),
            Product.base_price.between(band_low, band_high),
        )
        .limit(8)
    )
    related = [
        p for p in db.execute(related_stmt).scalars().unique().all() if any(v.stock_qty > 0 for v in p.variants)
    ]

    return ProductDetailOut(
        id=product.id,
        name=product.name,
        slug=product.slug,
        description=product.description,
        category_id=product.category_id,
        base_price=float(product.base_price),
        fabric=product.fabric,
        size_chart_cm_json=product.size_chart_cm_json,
        size_chart_in_json=product.size_chart_in_json,
        care_instructions=product.care_instructions,
        meta_title=product.meta_title,
        meta_description=product.meta_description,
        is_active=product.is_active,
        variants=variants_out,
        images=images_out,
        related_products=[
            RelatedProductOut(
                id=p.id, name=p.name, slug=p.slug, min_price=_min_price(p), primary_image_url=_primary_image_url(p)
            )
            for p in related
        ],
        estimated_delivery_days=estimated_delivery_days,
    )


def localize_product_detail(detail: ProductDetailOut, product: Product, lang: Language) -> ProductDetailOut:
    """Apply the EN/TA fallback (WP04-T21) to the two free-text fields that
    carry bilingual content on the PDP."""
    detail.name = localized(product, "name", lang) or detail.name
    detail.description = localized(product, "description", lang)
    return detail


# --- Search + autocomplete -------------------------------------------------


def search_products(db: Session, query: str, *, limit: int = 10) -> SearchResultOut:
    """Module 1.5 — matches name, category name, and tags; hidden products
    excluded; a "no results" state surfaces related (active) categories."""
    like = f"%{query.strip()}%"
    stmt = (
        select(Product)
        .join(Category, Product.category_id == Category.id)
        .options(selectinload(Product.variants), selectinload(Product.images))
        .where(
            Product.is_active.is_(True),
            or_(
                Product.name.ilike(like),
                Product.name_ta.ilike(like),
                Category.name.ilike(like),
                Product.tags.ilike(like),
            ),
        )
        .limit(limit)
    )
    matches = list(db.execute(stmt).scalars().unique().all())
    results = [_list_item_out(p) for p in matches]

    suggested_categories: list[CategoryOut] = []
    if not results:
        top_categories = db.execute(
            select(Category).where(Category.is_active.is_(True), Category.parent_id.is_(None)).limit(5)
        ).scalars().all()
        suggested_categories = [CategoryOut.model_validate(c) for c in top_categories]

    return SearchResultOut(query=query, results=results, suggested_categories=suggested_categories)
