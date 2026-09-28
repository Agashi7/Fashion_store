"""Regression tests for a real pentest pass against the products module.
Each test pins one finding from that pass — see frontend/README.md's
Phase F41 notes for the full write-up of how each was found and proven
exploitable before being fixed here.
"""
import pytest
from pydantic import ValidationError

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.products import csv_io
from app.modules.products import service as product_service
from app.modules.products.models import Product, ProductVariant
from app.modules.products.schemas import (
    CategoryCreateIn,
    ProductCreateIn,
    ProductUpdateIn,
    VariantIn,
    VariantUpdateIn,
)
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.STAFF) -> str:
    staff = Staff(name="Pentest Staff", phone="+919000000199", password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _category(db_session, slug="pentest-cat"):
    return product_service.create_category(db_session, CategoryCreateIn(name="Pentest", slug=slug))


# --- CRITICAL: negative price becomes an unlimited discount -----------------


def test_variant_price_must_be_positive():
    with pytest.raises(ValidationError):
        VariantIn(size="M", color="Red", sku="X", price=-500.50, stock_qty=1)
    with pytest.raises(ValidationError):
        VariantIn(size="M", color="Red", sku="X", price=0, stock_qty=1)


def test_product_base_price_must_be_positive():
    with pytest.raises(ValidationError):
        ProductCreateIn(name="X", slug="x", category_id="c", base_price=-9999)


def test_create_product_with_negative_price_rejected_at_the_api(client, db_session):
    """The exploit as actually run: POST /products with a negative
    variant price used to return 201 and the product was immediately
    live on the public PDP — mixing it into a real cart discounted a
    genuine purchase (₹5000 -> ₹4499.50). Must now 422 before a row is
    ever written."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    category = _category(db_session)

    resp = client.post(
        "/api/v1/products",
        json={
            "name": "Exploit Product", "slug": "exploit-negative-price", "category_id": category.id,
            "base_price": -9999,
            "variants": [{"size": "M", "color": "Red", "sku": "EXPLOIT-1", "price": -500.50, "stock_qty": 10}],
        },
        headers=headers,
    )
    assert resp.status_code == 422
    assert db_session.query(Product).filter(Product.slug == "exploit-negative-price").first() is None


def test_variant_update_price_must_be_positive():
    with pytest.raises(ValidationError):
        VariantUpdateIn(price=-1)


def test_product_update_base_price_must_be_positive():
    with pytest.raises(ValidationError):
        ProductUpdateIn(base_price=-1)


# --- HIGH (F41): PATCH variant bypassed the negative-stock guard, fixed by --
# --- removing stock_qty from this endpoint's surface entirely (Audit -------
# --- module pentest, round 2) ------------------------------------------------


def test_variant_update_schema_has_no_stock_qty_field():
    """F41 originally closed this by validating stock_qty >= 0 on
    VariantUpdateIn. A later pentest pass found the deeper problem: this
    endpoint let stock be set to an arbitrary number at all, with no
    reason recorded and no audit trail — unlike
    POST /variants/{id}/adjust-stock, the one place a stock change is
    meant to happen (Module 9.4). The field no longer exists here."""
    assert "stock_qty" not in VariantUpdateIn.model_fields


def test_patch_variant_with_stock_qty_in_body_ignores_it(client, db_session):
    """An extra `stock_qty` key in the request body is silently ignored
    (pydantic's default extra="ignore") rather than validated or
    applied — stock changes only ever happen through adjust-stock now."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    category = _category(db_session, slug="pentest-cat-2")
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Stock Target", slug="stock-target", category_id=category.id, base_price=500,
            variants=[VariantIn(size="M", color="Blue", sku="STOCK-TARGET-1", price=500, stock_qty=10)],
        ),
    )
    variant_id = product.variants[0].id

    resp = client.patch(f"/api/v1/products/admin/variants/{variant_id}", json={"stock_qty": -100}, headers=headers)
    assert resp.status_code == 200, resp.text

    db_session.refresh(product.variants[0])
    assert product.variants[0].stock_qty == 10  # untouched — stock_qty was ignored, not applied


def test_variant_stock_qty_defaults_and_create_reject_negative():
    with pytest.raises(ValidationError):
        VariantIn(size="M", color="Red", sku="X", price=100, stock_qty=-1)


# --- MEDIUM: CSV export was vulnerable to formula injection ------------------


def test_csv_export_defuses_formula_looking_product_name(db_session):
    """A product named `=cmd|'/c calc'!A1` used to export byte-for-byte
    into the CSV cell, which Excel/LibreOffice/Sheets evaluates as a
    formula the moment the store owner opens their own catalog export."""
    category = _category(db_session, slug="pentest-cat-3")
    product_service.create_product(
        db_session,
        ProductCreateIn(
            name="=cmd|'/c calc'!A1", slug="formula-name", category_id=category.id, base_price=10,
            variants=[VariantIn(size="S", color="Red", sku="CSV-INJ-1", price=10, stock_qty=1)],
        ),
    )

    csv_text = csv_io.export_catalog_csv(db_session)
    row = next(line for line in csv_text.splitlines() if "CSV-INJ-1" in line)
    name_cell = row.split(",")[1]
    # Defused with a leading quote (the standard mitigation) — a
    # spreadsheet app reads a quote-led cell as forced-text rather than
    # evaluating it, even though the original characters still follow.
    assert name_cell[0] == "'"
    assert name_cell[1] == "="


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", "\t", "\r"])
def test_csv_safe_defuses_every_formula_prefix(prefix):
    assert csv_io._csv_safe(f"{prefix}evil").startswith("'")


def test_csv_safe_leaves_ordinary_text_untouched():
    assert csv_io._csv_safe("Kovilpatti Cotton Saree") == "Kovilpatti Cotton Saree"
    assert csv_io._csv_safe("") == ""


# --- MEDIUM: an over-length field crashed with a raw 500 ---------------------


def test_overlong_product_name_rejected_cleanly_not_a_500(client, db_session):
    """The `products.name` column is String(300); a 5000-char name used
    to bypass Pydantic (no `max_length`) and hit the DB's own length
    constraint, surfacing as an unhandled 500 instead of a 422."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    category = _category(db_session, slug="pentest-cat-4")

    resp = client.post(
        "/api/v1/products",
        json={
            "name": "A" * 5000, "slug": "overlong-name", "category_id": category.id, "base_price": 10,
            "variants": [],
        },
        headers=headers,
    )
    assert resp.status_code == 422
    assert db_session.query(Product).filter(Product.slug == "overlong-name").first() is None


def test_overlong_variant_sku_rejected_cleanly():
    with pytest.raises(ValidationError):
        VariantIn(size="M", color="Red", sku="S" * 100, price=10, stock_qty=1)


# --- LOW: limit=-1 silently slipped past validation --------------------------


def test_products_endpoint_rejects_negative_limit(client):
    """`limit=100000` and `offset=-999` both already 422'd; `limit=-1`
    passed validation (no floor) and became a negative Python slice,
    silently dropping the last row rather than erroring."""
    resp = client.get("/api/v1/products", params={"limit": -1})
    assert resp.status_code == 422


def test_admin_products_endpoint_rejects_negative_limit(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    resp = client.get("/api/v1/products/admin", params={"limit": -1}, headers=headers)
    assert resp.status_code == 422
