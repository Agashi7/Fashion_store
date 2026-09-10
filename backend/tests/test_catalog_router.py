"""HTTP-level smoke test for the catalog router — service-layer tests don't
catch request/response wiring bugs (wrong response_model, path collisions,
role-dependency mistakes)."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.STAFF) -> str:
    staff = Staff(name="Cataloguer", phone="+919000000099", password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def test_full_catalog_flow_via_http(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post("/api/v1/categories", json={"name": "Women", "slug": "women"}, headers=headers)
    assert resp.status_code == 201, resp.text
    category_id = resp.json()["id"]

    resp = client.post(
        "/api/v1/products",
        json={
            "name": "Cotton Saree",
            "slug": "cotton-saree",
            "category_id": category_id,
            "base_price": 1200,
            "variants": [{"size": "Free", "color": "Red", "sku": "SAREE-1", "price": 1200, "stock_qty": 10}],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["variants"][0]["in_stock"] is True

    resp = client.get("/api/v1/products")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1

    resp = client.get("/api/v1/products/cotton-saree")
    assert resp.status_code == 200
    assert resp.json()["name"] == "Cotton Saree"

    resp = client.get("/api/v1/search", params={"q": "saree"})
    assert resp.status_code == 200
    assert len(resp.json()["results"]) == 1

    resp = client.get("/api/v1/categories/tree")
    assert resp.status_code == 200
    assert resp.json()[0]["slug"] == "women"


def test_catalog_mutation_requires_staff_auth(client):
    resp = client.post("/api/v1/categories", json={"name": "Women", "slug": "women"})
    assert resp.status_code == 401
