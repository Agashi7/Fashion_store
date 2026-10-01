"""Catalog endpoints: categories, products/variants/images (admin CRUD),
the public PLP/PDP, and search+autocomplete.

Ref: Master Plan WP04. Catalog mutation endpoints are `require_any_staff`
(Owner or Staff) rather than Owner-only: Module 9 frames catalog upkeep as
"built for non-technical staff," and Module 13.1 only carves financial
reports and payment/settings out of the Staff role — catalog editing isn't
named as restricted.
"""
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_any_staff
from app.core.i18n import Language, localized
from app.core.media import upload_image
from app.modules.audit.service import record_audit
from app.modules.products import csv_io, service, stock
from app.modules.products.models import Category, Product, ProductVariant
from app.modules.products.schemas import (
    AdjustStockIn,
    CategoryCreateIn,
    CategoryOut,
    CategoryTreeNode,
    CategoryUpdateIn,
    ImageOut,
    ImportSummaryOut,
    ProductAdminListOut,
    ProductAdminOut,
    ProductCreateIn,
    ProductDetailOut,
    ProductFacetsOut,
    ProductListOut,
    ProductUpdateIn,
    SearchResultOut,
    VariantIn,
    VariantOut,
    VariantUpdateIn,
)
from app.modules.products.service import ListingFilters, SortOption
from app.modules.reviews import service as reviews_service
from app.modules.reviews.schemas import ProductReviewsOut
from app.modules.settings.service import check_serviceability
from app.modules.staff.models import Staff
from app.modules.wishlist.service import notify_discount_alerts, notify_restock_alerts

router = APIRouter(tags=["catalog"])


def _build_tree_node(
    category: Category, *, include_inactive: bool = False, lang: Language = "en"
) -> CategoryTreeNode:
    node = CategoryTreeNode.model_validate(category)
    if lang != "en":
        node.name = localized(category, "name", lang) or node.name
        node.description = localized(category, "description", lang)
    node.children = [
        _build_tree_node(c, include_inactive=include_inactive, lang=lang)
        for c in category.children
        if include_inactive or c.is_active
    ]
    return node


# --- Categories -----------------------------------------------------------


@router.get("/categories/tree", response_model=list[CategoryTreeNode])
def category_tree(lang: Language = "en", db: Session = Depends(get_db)) -> list[CategoryTreeNode]:
    return [_build_tree_node(c, lang=lang) for c in service.get_category_tree(db)]


# Registered as its own literal path rather than a flag on the public
# tree above, which any shopper can call — a hidden category's very
# existence is staff-only information.
@router.get(
    "/categories/admin",
    response_model=list[CategoryTreeNode],
    dependencies=[Depends(require_any_staff)],
)
def category_tree_admin(db: Session = Depends(get_db)) -> list[CategoryTreeNode]:
    """Every category, active or not (F37).

    `/categories/tree` hardcodes `is_active` at every level — correct for
    the storefront, but it meant the admin Categories page (which reads
    that same endpoint *and* offers a deactivate toggle) made a category
    vanish the moment it was disabled, with no way left to re-enable it.
    Same one-way-door shape as the `GET /products` gap `GET
    /products/admin` closed in F7.
    """
    return [_build_tree_node(c, include_inactive=True) for c in service.get_category_tree_admin(db)]


@router.post("/categories", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreateIn, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> Category:
    category = service.create_category(db, payload)
    record_audit(
        db, staff=acting_staff, action="category.create", entity_type="category",
        entity_id=category.id, after=payload.model_dump(),
    )
    db.commit()
    return category


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: str,
    payload: CategoryUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> Category:
    before = db.get(Category, category_id)
    before_snapshot = (
        {"name": before.name, "slug": before.slug, "parent_id": before.parent_id, "is_active": before.is_active}
        if before is not None else None
    )
    category = service.update_category(db, category_id, payload)
    record_audit(
        db, staff=acting_staff, action="category.update", entity_type="category",
        entity_id=category.id, before=before_snapshot, after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    return category


# --- Products: PLP / PDP / search (public) --------------------------------


def _localize_list_names(db: Session, items: list, lang: Language) -> None:
    """Listing/search results come from a language-neutral cache, so Tamil is
    applied afterwards: one query for the page's `name_ta` values, falling back
    to the English name for any product without one."""
    if lang == "en" or not items:
        return
    rows = db.execute(select(Product.id, Product.name_ta).where(Product.id.in_([item.id for item in items]))).all()
    tamil = {row.id: row.name_ta for row in rows if row.name_ta}
    for item in items:
        item.name = tamil.get(item.id, item.name)


@router.get("/products", response_model=ProductListOut)
def list_products(
    db: Session = Depends(get_db),
    category_id: str | None = None,
    size: str | None = None,
    color: str | None = None,
    fabric: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    in_stock_only: bool = False,
    on_discount_only: bool = False,
    sort: SortOption = SortOption.NEWEST,
    # `ge=1`: without a floor, `limit=-1` passed validation and became a
    # negative Python slice (`all_matches[offset : offset - 1]`), silently
    # dropping the last row instead of the clean 422 an out-of-range
    # `limit=100000` already got.
    limit: int = Query(default=24, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    lang: Language = "en",
) -> ProductListOut:
    filters = ListingFilters(
        category_id=category_id, size=size, color=color, fabric=fabric,
        min_price=min_price, max_price=max_price, in_stock_only=in_stock_only,
        on_discount_only=on_discount_only, sort=sort, limit=limit, offset=offset,
    )
    items, total = service.list_products(db, filters)
    _localize_list_names(db, items, lang)
    return ProductListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/products/facets", response_model=ProductFacetsOut)
def product_facets(
    db: Session = Depends(get_db),
    category_id: str | None = None,
    size: str | None = None,
    color: str | None = None,
    fabric: str | None = None,
    min_price: float | None = None,
    max_price: float | None = None,
    in_stock_only: bool = False,
    on_discount_only: bool = False,
) -> ProductFacetsOut:
    """F15 — real fabric/colour option lists with counts for the PLP
    sidebar. Registered ahead of `/products/{slug}` below for the same
    reason `/products/admin` is — that route would otherwise swallow a
    request for this literal path as slug="facets"."""
    filters = ListingFilters(
        category_id=category_id, size=size, color=color, fabric=fabric,
        min_price=min_price, max_price=max_price, in_stock_only=in_stock_only,
        on_discount_only=on_discount_only,
    )
    return service.get_product_facets(db, filters)


@router.get("/products/admin", response_model=ProductAdminListOut, dependencies=[Depends(require_any_staff)])
def admin_list_products(
    db: Session = Depends(get_db),
    category_id: str | None = None,
    is_active: bool | None = None,
    q: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ProductAdminListOut:
    """F7 (admin catalog UI) — separate from the public `GET /products`
    above, which always excludes inactive products (a real gap for staff
    who need to find and re-activate one). See service.admin_list_products.
    Registered here, ahead of `/products/{slug}` below — that route would
    otherwise swallow a request for this literal path as slug="admin".

    F24 — wrapped in ProductAdminListOut (items/total/limit/offset): the
    bare list this used to return gave a paginating caller no way to know
    how many products exist beyond the current page."""
    products, total = service.admin_list_products(db, category_id=category_id, is_active=is_active, q=q, limit=limit, offset=offset)
    return ProductAdminListOut(items=[service.to_admin_out(p) for p in products], total=total, limit=limit, offset=offset)


@router.get("/products/{slug}", response_model=ProductDetailOut)
def get_product(
    slug: str,
    db: Session = Depends(get_db),
    lang: Language = "en",
    pincode: str | None = Query(default=None, description="Used to estimate delivery window"),
) -> ProductDetailOut:
    delivery_days = None
    if pincode:
        serviceability = check_serviceability(db, pincode)
        delivery_days = serviceability.standard_delivery_days

    product = db.execute(select(Product).where(Product.slug == slug)).scalar_one_or_none()
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")

    detail = service.get_product_detail(db, slug, estimated_delivery_days=delivery_days)
    return service.localize_product_detail(detail, product, lang)


@router.get("/products/{slug}/reviews", response_model=ProductReviewsOut)
def get_product_reviews(slug: str, db: Session = Depends(get_db)) -> ProductReviewsOut:
    """Module 6.3 — approved reviews + the size-fit aggregation, kept as
    its own endpoint (not embedded in ProductDetailOut) so this module
    doesn't need to import the reviews module's service/models directly —
    only this router does, the same layering reviews/router.py's own
    admin/customer endpoints use."""
    product = db.execute(select(Product).where(Product.slug == slug)).scalar_one_or_none()
    # `not product.is_active` folded into the same 404 as "doesn't
    # exist" — a pentest pass found a withdrawn product's reviews stayed
    # publicly reachable at this URL even though the product itself is
    # hidden everywhere else (PDP, PLP, wishlist — see the wishlist
    # pentest's own W1 fix for the same "withdrawn = 404, not a
    # different error shape" reasoning).
    if product is None or not product.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return reviews_service.get_product_reviews(db, product.id)


@router.get("/search", response_model=SearchResultOut)
def search(q: str = Query(..., min_length=1), lang: Language = "en", db: Session = Depends(get_db)) -> SearchResultOut:
    result = service.search_products(db, q)
    _localize_list_names(db, result.results, lang)
    if lang != "en" and result.suggested_categories:
        by_id = {c.id: c for c in db.execute(select(Category).where(Category.id.in_([c.id for c in result.suggested_categories]))).scalars()}
        for suggestion in result.suggested_categories:
            category = by_id.get(suggestion.id)
            if category is not None:
                suggestion.name = localized(category, "name", lang) or suggestion.name
    return result


# --- Products: admin CRUD --------------------------------------------------


@router.post("/products", response_model=ProductAdminOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreateIn, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
):
    product = service.create_product(db, payload)
    record_audit(
        db, staff=acting_staff, action="product.create", entity_type="product",
        entity_id=product.id, after={"name": product.name, "slug": product.slug},
    )
    db.commit()
    return service.to_admin_out(service.get_product_or_404(db, product.id))


@router.get("/products/admin/export.csv", dependencies=[Depends(require_any_staff)])
def export_catalog(db: Session = Depends(get_db)) -> Response:
    """Module 9.2 — registered before `/products/admin/{product_id}` below:
    without that ordering, a request for this literal path would instead
    match the parameterized route with product_id="export.csv"."""
    csv_text = csv_io.export_catalog_csv(db)
    return Response(
        content=csv_text, media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=catalog_export.csv"},
    )


@router.post("/products/admin/import", response_model=ImportSummaryOut)
async def import_catalog(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> ImportSummaryOut:
    contents = (await file.read()).decode("utf-8-sig")  # -sig: tolerate a BOM from Excel-saved CSVs
    summary = csv_io.import_catalog_csv(db, contents)
    record_audit(
        db, staff=acting_staff, action="catalog.import", entity_type="product", entity_id="bulk",
        after={
            "products_created": summary.products_created, "products_updated": summary.products_updated,
            "variants_created": summary.variants_created, "variants_updated": summary.variants_updated,
            "error_count": len(summary.errors),
            # A pentest pass found this recorded only aggregate counts —
            # no trace of what actually changed, unlike every other
            # RBAC-3-compliant mutation in this app. csv_io.py's own
            # ImportSummary caps this list, so no further truncation
            # needed here.
            "price_changes": summary.price_changes,
        },
    )
    db.commit()
    return ImportSummaryOut(
        products_created=summary.products_created, products_updated=summary.products_updated,
        variants_created=summary.variants_created, variants_updated=summary.variants_updated,
        errors=summary.errors,
    )


@router.get("/products/admin/variants/by-barcode/{barcode}", response_model=VariantOut)
def get_variant_by_barcode(
    barcode: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> VariantOut:
    """Module 9.4 — staff scan/type a barcode during physical-shop
    reconciliation to see the matching online variant and its live stock."""
    variant = stock.get_variant_by_barcode(db, barcode)
    product = service.get_product_or_404(db, variant.product_id)
    return service.variant_out(variant, product.low_stock_threshold)


@router.post("/products/admin/variants/{variant_id}/adjust-stock", response_model=VariantOut)
def adjust_variant_stock(
    variant_id: str,
    payload: AdjustStockIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> VariantOut:
    """Module 9.4 — records a physical-shop sale (delta<0) or a stock
    correction (delta>0) against the online count."""
    variant, stock_before = stock.adjust_stock(db, variant_id, delta=payload.delta)
    record_audit(
        db, staff=acting_staff, action="variant.adjust_stock", entity_type="product_variant", entity_id=variant.id,
        before={"stock_qty": stock_before}, after={"stock_qty": variant.stock_qty, "delta": payload.delta, "reason": payload.reason},
    )
    db.commit()
    db.refresh(variant)
    product = service.get_product_or_404(db, variant.product_id)
    # Fired only now, after the stock change and its audit row are both
    # durable — see stock.py::adjust_stock's own comment on why these
    # used to fire too early.
    stock.maybe_alert_low_stock(db, variant, product, stock_before=stock_before)
    if stock_before == 0 and variant.stock_qty > 0:
        notify_restock_alerts(db, variant)
    return service.variant_out(variant, product.low_stock_threshold)


@router.get("/products/admin/{product_id}", response_model=ProductAdminOut)
def get_product_admin(
    product_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
):
    return service.to_admin_out(service.get_product_or_404(db, product_id))


@router.patch("/products/admin/{product_id}", response_model=ProductAdminOut)
def update_product(
    product_id: str,
    payload: ProductUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
):
    before = service.get_product_or_404(db, product_id)
    before_snapshot = {"name": before.name, "base_price": float(before.base_price), "is_active": before.is_active}
    product = service.update_product(db, product_id, payload)
    record_audit(
        db, staff=acting_staff, action="product.update", entity_type="product",
        entity_id=product.id, before=before_snapshot, after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    return service.to_admin_out(service.get_product_or_404(db, product_id))


@router.post("/products/admin/{product_id}/variants", response_model=VariantOut, status_code=status.HTTP_201_CREATED)
def add_variant(
    product_id: str,
    payload: VariantIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
):
    variant = service.add_variant(db, product_id, payload)
    record_audit(
        db, staff=acting_staff, action="variant.create", entity_type="product_variant",
        entity_id=variant.id, after=payload.model_dump(),
    )
    db.commit()
    product = service.get_product_or_404(db, product_id)
    return service.variant_out(variant, product.low_stock_threshold)


@router.patch("/products/admin/variants/{variant_id}", response_model=VariantOut)
def update_variant(
    variant_id: str,
    payload: VariantUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
):
    before = db.get(ProductVariant, variant_id)
    price_before = float(before.price) if before is not None else None
    before_snapshot = (
        {
            "size": before.size, "color": before.color, "price": float(before.price),
            "out_of_stock_behavior": before.out_of_stock_behavior.value, "is_active": before.is_active,
        }
        if before is not None else None
    )
    variant = service.update_variant(db, variant_id, payload)
    record_audit(
        db, staff=acting_staff, action="variant.update", entity_type="product_variant",
        entity_id=variant.id, before=before_snapshot, after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    db.refresh(variant)
    product = service.get_product_or_404(db, variant.product_id)
    # Fired only now, after the price change and its audit row are both
    # durable — see service.py::update_variant's own comment on why this
    # used to fire too early. Compared against `price_before`, not
    # `before.price` itself: `before` and
    # `variant` are the same identity-mapped row, so by now `before.price`
    # would already reflect the *new* price, not the one being compared
    # against.
    if price_before is not None and payload.price is not None and payload.price < price_before:
        notify_discount_alerts(db, variant, new_price=float(variant.price))
    return service.variant_out(variant, product.low_stock_threshold)


@router.post("/products/admin/{product_id}/images", response_model=ImageOut, status_code=status.HTTP_201_CREATED)
async def upload_product_image(
    product_id: str,
    file: UploadFile = File(...),
    is_primary: bool = False,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
):
    contents = await file.read()
    url = upload_image(contents, folder=f"products/{product_id}")
    image = service.add_image(db, product_id, url=url, is_primary=is_primary)
    record_audit(
        db, staff=acting_staff, action="product_image.upload", entity_type="product_image",
        entity_id=image.id, after={"url": url, "is_primary": is_primary},
    )
    db.commit()
    return image


@router.delete("/products/admin/{product_id}/images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product_image(
    product_id: str,
    image_id: str,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> None:
    before = service.delete_image(db, product_id, image_id)
    record_audit(
        db, staff=acting_staff, action="product_image.delete", entity_type="product_image",
        entity_id=image_id, before=before,
    )
    db.commit()
