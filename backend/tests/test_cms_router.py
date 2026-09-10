"""HTTP-level smoke test for WP17's banner + policy-page endpoints."""
from datetime import timedelta

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.core.time import utcnow
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, phone="+919444500001") -> str:
    staff = Staff(name="Content Editor", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def test_banner_admin_crud_and_public_listing_via_http(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()

    resp = client.post(
        "/api/v1/banners/admin",
        json={
            "image_url": "https://example.com/b.jpg", "title": "Deepavali Sale",
            "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    banner_id = resp.json()["id"]

    resp = client.get("/api/v1/banners")
    assert resp.status_code == 200, resp.text
    assert any(b["id"] == banner_id for b in resp.json())

    resp = client.patch(f"/api/v1/banners/admin/{banner_id}", json={"is_active": False}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_active"] is False

    resp = client.get("/api/v1/banners")
    assert not any(b["id"] == banner_id for b in resp.json())  # now inactive

    resp = client.delete(f"/api/v1/banners/admin/{banner_id}", headers=headers)
    assert resp.status_code == 204


def test_banner_admin_endpoints_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/banners/admin")
    assert resp.status_code == 401
    resp = client.post("/api/v1/banners/admin", json={})
    assert resp.status_code == 401


def test_cms_page_admin_crud_and_public_read_via_http(client, db_session):
    token = _staff_token(db_session, phone="+919444500002")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/pages/admin",
        json={"slug": "faq", "title_en": "FAQ", "content_en": "Some answers."},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text

    resp = client.get("/api/v1/pages/faq")
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "slug": "faq", "title": "FAQ", "content": "Some answers.", "updated_at": resp.json()["updated_at"],
    }

    resp = client.patch("/api/v1/pages/admin/faq", json={"content_en": "Updated answers."}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["content_en"] == "Updated answers."

    resp = client.get("/api/v1/pages/admin", headers=headers)
    assert resp.status_code == 200, resp.text
    assert any(p["slug"] == "faq" for p in resp.json())


def test_cms_page_admin_endpoints_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/pages/admin")
    assert resp.status_code == 401


def test_public_page_not_found_returns_404(client, db_session):
    resp = client.get("/api/v1/pages/does-not-exist")
    assert resp.status_code == 404
