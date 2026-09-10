"""Catalog ops — Master Plan WP10: bulk CSV import/export, low-stock owner
alert, barcode reconciliation.
"""
from app.modules.products import csv_io
from app.modules.products import service as product_service
from app.modules.products import stock as stock_service
from app.modules.products.models import Product, ProductVariant
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn


def _seed_product(db_session, slug="csvitem", price=500, stock_qty=10, threshold=5, barcode=None):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name=f"Item {slug}", slug=slug, category_id=category.id, base_price=price,
            low_stock_threshold=threshold,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock_qty, barcode=barcode)],
        ),
    )


def test_export_then_import_round_trips_unchanged(db_session):
    _seed_product(db_session, slug="roundtrip")

    csv_text = csv_io.export_catalog_csv(db_session)
    assert "roundtrip" in csv_text

    summary = csv_io.import_catalog_csv(db_session, csv_text)
    assert summary.errors == []
    assert summary.products_updated == 1  # already existed — updated, not created
    assert summary.variants_updated == 1


def test_import_creates_new_product_and_variant(db_session):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Imported", slug="imported-cat"))
    csv_text = (
        "product_slug,product_name,product_name_ta,category_slug,base_price,fabric,tags,low_stock_threshold,"
        "product_is_active,sku,size,color,barcode,price,stock_qty,variant_is_active\n"
        f"new-item,New Item,,{ category.slug },300,Cotton,,5,true,NEW-SKU-1,M,Blue,,300,20,true\n"
    )
    summary = csv_io.import_catalog_csv(db_session, csv_text)
    assert summary.errors == []
    assert summary.products_created == 1
    assert summary.variants_created == 1

    product = db_session.query(Product).filter_by(slug="new-item").one()
    assert product.category_id == category.id
    variant = db_session.query(ProductVariant).filter_by(sku="NEW-SKU-1").one()
    assert variant.stock_qty == 20


def test_import_bad_row_isolated_good_rows_still_commit(db_session):
    category = product_service.create_category(db_session, CategoryCreateIn(name="Mixed", slug="mixed-cat"))
    csv_text = (
        "product_slug,product_name,product_name_ta,category_slug,base_price,fabric,tags,low_stock_threshold,"
        "product_is_active,sku,size,color,barcode,price,stock_qty,variant_is_active\n"
        f"good-item,Good Item,,{ category.slug },100,,,5,true,GOOD-SKU,M,Red,,100,10,true\n"
        "bad-item,Bad Item,,nonexistent-category,100,,,5,true,BAD-SKU,M,Red,,100,10,true\n"
    )
    summary = csv_io.import_catalog_csv(db_session, csv_text)
    assert summary.products_created == 1
    assert len(summary.errors) == 1
    assert "Line 3" in summary.errors[0]

    assert db_session.query(Product).filter_by(slug="good-item").one_or_none() is not None
    assert db_session.query(Product).filter_by(slug="bad-item").one_or_none() is None


def test_low_stock_alert_fires_once_on_crossing_into_threshold(db_session, fake_whatsapp):
    import os

    os.environ["OWNER_WHATSAPP_NUMBER"] = "+919000099999"
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        product = _seed_product(db_session, slug="alerttest", stock_qty=6, threshold=5)
        variant = product.variants[0]

        # 6 -> 5: crosses at-or-below the threshold for the first time.
        stock_service.adjust_stock(db_session, variant.id, delta=-1)
        assert len(fake_whatsapp.sent) == 1
        assert fake_whatsapp.sent[0]["template_name"] == "low_stock_alert"

        # 5 -> 4: still low, but already alerted — must not fire again.
        stock_service.adjust_stock(db_session, variant.id, delta=-1)
        assert len(fake_whatsapp.sent) == 1
    finally:
        del os.environ["OWNER_WHATSAPP_NUMBER"]
        get_settings.cache_clear()


def test_low_stock_alert_skipped_when_owner_number_not_configured(db_session, fake_whatsapp):
    product = _seed_product(db_session, slug="noalert", stock_qty=6, threshold=5)
    stock_service.adjust_stock(db_session, product.variants[0].id, delta=-1)
    assert fake_whatsapp.sent == []


def test_adjust_stock_cannot_go_negative(db_session):
    import pytest
    from fastapi import HTTPException

    product = _seed_product(db_session, slug="negtest", stock_qty=2)
    with pytest.raises(HTTPException) as exc_info:
        stock_service.adjust_stock(db_session, product.variants[0].id, delta=-5)
    assert exc_info.value.status_code == 400


def test_barcode_lookup_finds_variant(db_session):
    product = _seed_product(db_session, slug="barcodetest", barcode="8901234567890")
    variant = stock_service.get_variant_by_barcode(db_session, "8901234567890")
    assert variant.id == product.variants[0].id


def test_barcode_lookup_missing_raises_404(db_session):
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        stock_service.get_variant_by_barcode(db_session, "0000000000000")
    assert exc_info.value.status_code == 404
