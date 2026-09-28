"""Catalog — Master Plan WP04 done-when checks (T15-T21)."""
import pytest
from fastapi import HTTPException

from app.modules.products import service
from app.modules.products.models import Category, Product
from app.modules.products.schemas import (
    CategoryCreateIn,
    ProductCreateIn,
    ProductUpdateIn,
    VariantIn,
    VariantUpdateIn,
)
from app.modules.products.service import ListingFilters, SortOption


def _make_category(db_session, name="Women", slug="women") -> Category:
    return service.create_category(db_session, CategoryCreateIn(name=name, slug=slug))


def _make_product(db_session, category: Category, **overrides) -> Product:
    data = dict(
        name="Cotton Saree",
        slug="cotton-saree",
        category_id=category.id,
        base_price=1200,
        variants=[VariantIn(size="Free", color="Red", sku="SAREE-RED-FREE", price=1200, stock_qty=10)],
    )
    data.update(overrides)
    return service.create_product(db_session, ProductCreateIn(**data))


def test_T15_subcategories_nest_and_product_can_sit_in_two_categories(db_session):
    women = _make_category(db_session, "Women", "women")
    ethnic = service.create_category(
        db_session, CategoryCreateIn(name="Ethnic Wear", slug="ethnic-wear", parent_id=women.id)
    )
    assert ethnic.parent_id == women.id

    kids = _make_category(db_session, "Kids", "kids")
    product = _make_product(
        db_session, kids, name="Festive Kurta", slug="festive-kurta",
        secondary_category_ids=[ethnic.id],
        variants=[VariantIn(size="M", color="Yellow", sku="KURTA-Y-M", price=800, stock_qty=5)],
    )
    assert product.category_id == kids.id
    assert {c.id for c in product.secondary_categories} == {ethnic.id}


def test_T16_variant_price_override_and_stock(db_session):
    category = _make_category(db_session)
    product = _make_product(
        db_session, category,
        variants=[
            VariantIn(size="M", color="Red", sku="SAREE-RED-M", price=1200, stock_qty=10),
            VariantIn(size="XXL", color="Red", sku="SAREE-RED-XXL", price=1250, stock_qty=3),
        ],
    )
    prices = {v.size: float(v.price) for v in product.variants}
    assert prices["XXL"] == 1250
    assert prices["M"] == 1200


def test_STK_5_out_of_stock_variant_disabled_without_disabling_product(db_session):
    category = _make_category(db_session)
    product = _make_product(
        db_session, category,
        variants=[
            VariantIn(size="M", color="Red", sku="A-M", price=1200, stock_qty=0),  # auto_hide default
            VariantIn(size="L", color="Red", sku="A-L", price=1200, stock_qty=5),
        ],
    )
    assert product.is_active is True

    detail = service.get_product_detail(db_session, product.slug)
    sizes = {v.size for v in detail.variants}
    assert sizes == {"L"}  # the zero-stock auto_hide variant is hidden, not the product


def test_low_stock_message_on_pdp(db_session):
    category = _make_category(db_session)
    product = _make_product(
        db_session, category,
        low_stock_threshold=5,
        variants=[VariantIn(size="M", color="Red", sku="LOW-M", price=1200, stock_qty=2)],
    )
    detail = service.get_product_detail(db_session, product.slug)
    assert detail.variants[0].low_stock_message == "Only 2 left"


def test_notify_me_variant_stays_visible_when_out_of_stock(db_session):
    category = _make_category(db_session)
    product = _make_product(
        db_session, category,
        variants=[
            VariantIn(
                size="S", color="Blue", sku="NOTIFY-S", price=999, stock_qty=0,
                out_of_stock_behavior="notify_me",
            )
        ],
    )
    detail = service.get_product_detail(db_session, product.slug)
    assert len(detail.variants) == 1
    assert detail.variants[0].in_stock is False


def test_T18_plp_filters_combine_with_correct_counts(db_session):
    category = _make_category(db_session)
    _make_product(
        db_session, category, name="Cheap Red M", slug="cheap-red-m", base_price=500,
        variants=[VariantIn(size="M", color="Red", sku="F1", price=500, stock_qty=5)],
    )
    _make_product(
        db_session, category, name="Costly Blue L", slug="costly-blue-l", base_price=5000,
        variants=[VariantIn(size="L", color="Blue", sku="F2", price=5000, stock_qty=5)],
    )

    items, total = service.list_products(db_session, ListingFilters(color="Red", size="M"))
    assert total == 1
    assert items[0].slug == "cheap-red-m"

    items, total = service.list_products(db_session, ListingFilters(min_price=1000))
    assert total == 1
    assert items[0].slug == "costly-blue-l"


def test_T18_cache_invalidates_on_product_update(db_session):
    category = _make_category(db_session)
    product = _make_product(db_session, category)

    items, total = service.list_products(db_session, ListingFilters())
    assert total == 1
    assert items[0].name == "Cotton Saree"

    from app.modules.products.schemas import ProductUpdateIn

    service.update_product(db_session, product.id, ProductUpdateIn(name="Renamed Saree"))

    items, total = service.list_products(db_session, ListingFilters())
    assert items[0].name == "Renamed Saree"  # stale cache would still say "Cotton Saree"


def test_T18_sort_price_asc_desc(db_session):
    category = _make_category(db_session)
    _make_product(
        db_session, category, name="Mid", slug="mid", base_price=1000,
        variants=[VariantIn(size="M", color="Red", sku="S1", price=1000, stock_qty=1)],
    )
    _make_product(
        db_session, category, name="Cheap", slug="cheap", base_price=300,
        variants=[VariantIn(size="M", color="Red", sku="S2", price=300, stock_qty=1)],
    )
    _make_product(
        db_session, category, name="Costly", slug="costly", base_price=3000,
        variants=[VariantIn(size="M", color="Red", sku="S3", price=3000, stock_qty=1)],
    )

    items, _ = service.list_products(db_session, ListingFilters(sort=SortOption.PRICE_ASC))
    assert [i.slug for i in items] == ["cheap", "mid", "costly"]

    items, _ = service.list_products(db_session, ListingFilters(sort=SortOption.PRICE_DESC))
    assert [i.slug for i in items] == ["costly", "mid", "cheap"]


def test_T19_related_products_exclude_out_of_stock_same_category(db_session):
    category = _make_category(db_session)
    anchor = _make_product(
        db_session, category, name="Anchor", slug="anchor", base_price=1000,
        variants=[VariantIn(size="M", color="Red", sku="R1", price=1000, stock_qty=5)],
    )
    _make_product(
        db_session, category, name="Similar In Stock", slug="similar-in-stock", base_price=1050,
        variants=[VariantIn(size="M", color="Blue", sku="R2", price=1050, stock_qty=5)],
    )
    _make_product(
        db_session, category, name="Similar Out Of Stock", slug="similar-oos", base_price=1050,
        variants=[VariantIn(size="M", color="Green", sku="R3", price=1050, stock_qty=0)],
    )

    detail = service.get_product_detail(db_session, anchor.slug)
    related_slugs = {p.slug for p in detail.related_products}
    assert related_slugs == {"similar-in-stock"}


def test_T20_search_matches_name_and_excludes_hidden(db_session):
    category = _make_category(db_session)
    _make_product(db_session, category, name="Blue Denim Jacket", slug="blue-denim-jacket")
    hidden = _make_product(
        db_session, category, name="Hidden Jacket", slug="hidden-jacket",
        variants=[VariantIn(size="M", color="Red", sku="HID-M", price=100, stock_qty=1)],
    )
    service.update_product(db_session, hidden.id, ProductUpdateIn(is_active=False))

    result = service.search_products(db_session, "jacket")
    slugs = {r.slug for r in result.results}
    assert slugs == {"blue-denim-jacket"}


def test_T20_no_results_suggests_categories(db_session):
    _make_category(db_session, "Men", "men")
    result = service.search_products(db_session, "nonexistent-zzz")
    assert result.results == []
    assert len(result.suggested_categories) >= 1


def test_T21_bilingual_fallback_to_english_when_tamil_missing(db_session):
    category = _make_category(db_session)
    product = _make_product(db_session, category)  # no name_ta set

    from app.core.i18n import localized

    assert localized(product, "name", "ta") == "Cotton Saree"
    assert localized(product, "name", "en") == "Cotton Saree"


def test_T21_bilingual_uses_tamil_when_present(db_session):
    category = _make_category(db_session)
    product = _make_product(db_session, category, name_ta="பருத்தி புடவை")

    from app.core.i18n import localized

    assert localized(product, "name", "ta") == "பருத்தி புடவை"


def test_duplicate_sku_rejected(db_session):
    category = _make_category(db_session)
    _make_product(db_session, category)
    with pytest.raises(HTTPException) as exc_info:
        _make_product(
            db_session, category, name="Another", slug="another",
            variants=[VariantIn(size="M", color="Red", sku="SAREE-RED-FREE", price=1200, stock_qty=1)],
        )
    assert exc_info.value.status_code == 409


def test_pincode_serviceability_check_still_works_with_catalog_installed(db_session):
    """Sanity check that WP02's serviceability check (used by the PDP for
    estimated delivery) isn't broken by the catalog addition."""
    from app.modules.settings import service as settings_service

    result = settings_service.check_serviceability(db_session, "000000")
    assert result.serviceable is False


def test_variant_update_ignores_a_stock_qty_field(db_session):
    """A pentest pass found `stock_qty` on this schema let stock be set
    to an arbitrary number with no reason recorded and no audit trail —
    unlike POST /variants/{id}/adjust-stock, the one place a stock
    change is meant to happen. The field no longer exists on
    VariantUpdateIn; an extra `stock_qty` key in the request body is
    just ignored (pydantic's default extra="ignore"), same as
    `marketing_consent` on the customer profile PATCH."""
    category = _make_category(db_session)
    product = _make_product(db_session, category)
    variant = product.variants[0]
    stock_before = variant.stock_qty

    updated = service.update_variant(db_session, variant.id, VariantUpdateIn(stock_qty=0))
    assert updated.stock_qty == stock_before
