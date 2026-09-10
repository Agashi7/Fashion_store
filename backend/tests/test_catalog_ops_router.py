"""HTTP-level smoke test for WP10's catalog-ops endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session) -> str:
    staff = Staff(name="Stocker", phone="+919333900001", password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def test_export_import_barcode_and_adjust_stock_via_http(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    category = product_service.create_category(db_session, CategoryCreateIn(name="HTTP Cat", slug="http-cat"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="HTTP Item", slug="http-item", category_id=category.id, base_price=250,
            variants=[VariantIn(size="M", color="Green", sku="HTTP-SKU-1", price=250, stock_qty=8, barcode="1112223334445")],
        ),
    )
    variant_id = product.variants[0].id

    resp = client.get("/api/v1/products/admin/export.csv", headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "http-item" in resp.text

    resp = client.post(
        "/api/v1/products/admin/import",
        files={"file": ("catalog.csv", resp.text, "text/csv")},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["errors"] == []

    resp = client.get("/api/v1/products/admin/variants/by-barcode/1112223334445", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["id"] == variant_id

    resp = client.post(
        f"/api/v1/products/admin/variants/{variant_id}/adjust-stock",
        json={"delta": -1, "reason": "Sold in-store"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["stock_qty"] == 7


def test_catalog_ops_endpoints_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/products/admin/export.csv")
    assert resp.status_code == 401
