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


def test_admin_category_tree_includes_deactivated_categories(client, db_session):
    """F37 regression: `/categories/tree` filters `is_active` at every
    level, so the admin Categories page — which read that endpoint *and*
    offered a deactivate toggle — made a category vanish the moment it
    was disabled, leaving no way to re-enable it. `/categories/admin`
    is what closes that one-way door.
    """
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    parent = client.post("/api/v1/categories", json={"name": "Sarees", "slug": "sarees-f37"}, headers=headers).json()
    child = client.post(
        "/api/v1/categories",
        json={"name": "Silk Sarees", "slug": "silk-sarees-f37", "parent_id": parent["id"]},
        headers=headers,
    ).json()

    client.patch(f"/api/v1/categories/{parent['id']}", json={"is_active": False}, headers=headers)
    client.patch(f"/api/v1/categories/{child['id']}", json={"is_active": False}, headers=headers)

    public = client.get("/api/v1/categories/tree").json()
    assert all(c["id"] != parent["id"] for c in public)  # correctly hidden from shoppers

    admin = client.get("/api/v1/categories/admin", headers=headers).json()
    admin_parent = next((c for c in admin if c["id"] == parent["id"]), None)
    assert admin_parent is not None, "a deactivated category must stay visible to staff"
    assert admin_parent["is_active"] is False
    # the deactivated *child* has to survive too, or a nested category
    # becomes just as unreachable as its parent was
    assert [c["id"] for c in admin_parent["children"]] == [child["id"]]


def test_admin_category_tree_is_staff_only(client, db_session):
    assert client.get("/api/v1/categories/admin").status_code == 401


def test_category_cannot_become_its_own_ancestor(client, db_session):
    """F37: `parent_id` is a plain self-FK with no DB guard — a cycle
    detaches the whole branch from the tree (unreachable from any root,
    and no longer a root itself), and a reachable cycle blows the stack
    in the recursive tree builder."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    parent = client.post("/api/v1/categories", json={"name": "P", "slug": "p-cycle-f37"}, headers=headers).json()
    child = client.post(
        "/api/v1/categories", json={"name": "C", "slug": "c-cycle-f37", "parent_id": parent["id"]}, headers=headers
    ).json()

    # self-parent
    resp = client.patch(f"/api/v1/categories/{parent['id']}", json={"parent_id": parent["id"]}, headers=headers)
    assert resp.status_code == 400, resp.text

    # parent pointed at its own descendant
    resp = client.patch(f"/api/v1/categories/{parent['id']}", json={"parent_id": child["id"]}, headers=headers)
    assert resp.status_code == 400, resp.text

    # the legitimate direction still works: detach the child to a root
    resp = client.patch(f"/api/v1/categories/{child['id']}", json={"parent_id": None}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["parent_id"] is None
