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


def test_admin_list_products_includes_inactive(client, db_session):
    """F7 — the public GET /products (list_products) hardcodes
    is_active.is_(True), so staff could never find a deactivated product
    through it. GET /products/admin exists precisely to fix that."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    category = product_service.create_category(db_session, CategoryCreateIn(name="Admin List Cat", slug="admin-list-cat"))
    active = product_service.create_product(
        db_session,
        ProductCreateIn(name="Active Item", slug="active-item", category_id=category.id, base_price=100),
    )
    inactive = product_service.create_product(
        db_session,
        ProductCreateIn(name="Inactive Item", slug="inactive-item", category_id=category.id, base_price=100, is_active=False),
    )

    resp = client.get("/api/v1/products", params={"category_id": category.id})
    assert inactive.slug not in {p["slug"] for p in resp.json()["items"]}

    resp = client.get("/api/v1/products/admin", params={"category_id": category.id}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    ids = {p["id"] for p in body["items"]}
    assert active.id in ids
    assert inactive.id in ids
    assert body["total"] == 2  # F24 — the real total, not just this page's count

    resp = client.get("/api/v1/products/admin", params={"category_id": category.id, "is_active": False}, headers=headers)
    body = resp.json()
    ids = {p["id"] for p in body["items"]}
    assert ids == {inactive.id}
    assert body["total"] == 1


def test_admin_list_products_total_reflects_full_count_beyond_page(client, db_session):
    """F24 — the whole point of wrapping this in items/total: total must
    stay the real full count even when limit caps what's returned in
    items, so a paginating caller isn't left guessing how many pages
    there are."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    category = product_service.create_category(db_session, CategoryCreateIn(name="Page Cat", slug="page-cat"))
    for i in range(5):
        product_service.create_product(
            db_session,
            ProductCreateIn(name=f"Page Item {i}", slug=f"page-item-{i}", category_id=category.id, base_price=100),
        )

    resp = client.get("/api/v1/products/admin", params={"category_id": category.id, "limit": 2, "offset": 0}, headers=headers)
    body = resp.json()
    assert len(body["items"]) == 2
    assert body["total"] == 5
    assert body["limit"] == 2
    assert body["offset"] == 0

    resp = client.get("/api/v1/products/admin", params={"category_id": category.id, "limit": 2, "offset": 4}, headers=headers)
    body = resp.json()
    assert len(body["items"]) == 1  # last page, only 1 left
    assert body["total"] == 5
