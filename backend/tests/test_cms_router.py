"""HTTP-level smoke test for WP17's banner + policy-page endpoints."""
from datetime import UTC, timedelta

import pytest
from sqlalchemy import select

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


def test_public_page_slug_list_shows_only_pages_that_exist(client, db_session):
    """F83 — the storefront footer links only to these."""
    assert client.get("/api/v1/pages").json() == []
    token = _staff_token(db_session, phone="+919444500003")
    client.post(
        "/api/v1/pages/admin",
        json={"slug": "return-policy", "title_en": "Returns", "content_en": "Seven days."},
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = client.get("/api/v1/pages")
    assert resp.status_code == 200
    assert resp.json() == ["return-policy"]


def test_public_page_not_found_returns_404(client, db_session):
    resp = client.get("/api/v1/pages/does-not-exist")
    assert resp.status_code == 404


# --- Pentest follow-up: mutation must not persist without its audit row ----


def _boom(*args, **kwargs):
    raise RuntimeError("simulated audit failure")


def test_banner_create_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    """A pentest pass found create_banner/update_banner/create_page/
    update_page/set_contact_message_read all committed on their own,
    before the router's own audit_log write — the same RBAC-3 gap
    already found and fixed in the settings module. A simulated audit
    failure still 500s, but before the fix the banner was already
    durably saved with no audit record for it at all."""
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()

    from app.modules.cms import router as cms_router

    monkeypatch.setattr(cms_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        client.post(
            "/api/v1/banners/admin",
            json={
                "image_url": "https://example.com/should-not-persist.jpg", "title": "Should Not Persist",
                "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
            },
            headers=headers,
        )
    db_session.rollback()

    from app.modules.cms.models import Banner

    assert db_session.query(Banner).filter_by(title="Should Not Persist").count() == 0


def test_banner_update_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    token = _staff_token(db_session, phone="+919444500003")
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()

    resp = client.post(
        "/api/v1/banners/admin",
        json={
            "image_url": "https://example.com/b.jpg", "title": "Original Title",
            "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    banner_id = resp.json()["id"]

    from app.modules.cms import router as cms_router

    monkeypatch.setattr(cms_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        client.patch(f"/api/v1/banners/admin/{banner_id}", json={"title": "Should Not Persist"}, headers=headers)
    db_session.rollback()

    from app.modules.cms.models import Banner

    reloaded = db_session.get(Banner, banner_id)
    assert reloaded.title == "Original Title"


def test_cms_page_create_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    token = _staff_token(db_session, phone="+919444500004")
    headers = {"Authorization": f"Bearer {token}"}

    from app.modules.cms import router as cms_router

    monkeypatch.setattr(cms_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        client.post(
            "/api/v1/pages/admin",
            json={"slug": "should-not-persist", "title_en": "X", "content_en": "Y"},
            headers=headers,
        )
    db_session.rollback()

    from app.modules.cms.models import CmsPage

    assert db_session.query(CmsPage).filter_by(slug="should-not-persist").count() == 0


def test_cms_page_update_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    token = _staff_token(db_session, phone="+919444500005")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/pages/admin",
        json={"slug": "return-policy-rollback", "title_en": "Return Policy", "content_en": "Original content."},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text

    from app.modules.cms import router as cms_router

    monkeypatch.setattr(cms_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        client.patch(
            "/api/v1/pages/admin/return-policy-rollback", json={"content_en": "Should not persist."}, headers=headers
        )
    db_session.rollback()

    from app.modules.cms.models import CmsPage

    reloaded = db_session.execute(
        select(CmsPage).where(CmsPage.slug == "return-policy-rollback")
    ).scalar_one()
    assert reloaded.content_en == "Original content."


def test_contact_message_mark_read_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    resp = client.post(
        "/api/v1/contact",
        json={"name": "Jane", "email": "jane@example.com", "message": "Hello"},
    )
    assert resp.status_code == 201, resp.text
    message_id = resp.json()["id"]

    token = _staff_token(db_session, phone="+919444500006")
    headers = {"Authorization": f"Bearer {token}"}

    from app.modules.cms import router as cms_router

    monkeypatch.setattr(cms_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        client.patch(f"/api/v1/contact/admin/{message_id}", json={"is_read": True}, headers=headers)
    db_session.rollback()

    from app.modules.cms.models import ContactMessage

    reloaded = db_session.get(ContactMessage, message_id)
    assert reloaded.is_read is False


# --- Pentest follow-up: page-edit audit trail keeps the prior text ---------


def test_cms_page_update_records_before_snapshot_in_audit_log(client, db_session):
    """A pentest pass found policy-page edits kept no record of the
    text they replaced — nothing showed what a page said before a
    staff member quietly rewrote it. The audit row's own `before`
    column now carries it."""
    token = _staff_token(db_session, phone="+919444500007")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/pages/admin",
        json={"slug": "terms-audit-trail", "title_en": "Terms", "content_en": "Version one."},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text

    resp = client.patch(
        "/api/v1/pages/admin/terms-audit-trail", json={"content_en": "Version two."}, headers=headers
    )
    assert resp.status_code == 200, resp.text

    from app.modules.audit.models import AuditLog

    row = (
        db_session.query(AuditLog)
        .filter_by(entity_type="cms_page", action="cms_page.update")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert row is not None
    assert '"Version one."' in row.before_value_json
    assert '"Version two."' in row.after_value_json


# --- Pentest follow-up: slug format / null-field validation over HTTP ------


@pytest.mark.parametrize("bad_slug", ["Terms", "terms with spaces", "terms?draft", "nested/page", "admin"])
def test_create_page_with_malformed_or_reserved_slug_returns_422(client, db_session, bad_slug):
    token = _staff_token(db_session, phone="+919444500008")
    headers = {"Authorization": f"Bearer {token}"}
    resp = client.post(
        "/api/v1/pages/admin",
        json={"slug": bad_slug, "title_en": "X", "content_en": "Y"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


def test_update_page_with_explicit_null_title_returns_422_not_500(client, db_session):
    token = _staff_token(db_session, phone="+919444500009")
    headers = {"Authorization": f"Bearer {token}"}
    client.post(
        "/api/v1/pages/admin",
        json={"slug": "null-field-page", "title_en": "X", "content_en": "Y"},
        headers=headers,
    )
    resp = client.patch("/api/v1/pages/admin/null-field-page", json={"title_en": None}, headers=headers)
    assert resp.status_code == 422, resp.text


def test_update_banner_with_explicit_null_image_url_returns_422_not_500(client, db_session):
    token = _staff_token(db_session, phone="+919444500010")
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()
    resp = client.post(
        "/api/v1/banners/admin",
        json={
            "image_url": "https://example.com/b.jpg", "title": "Null Field Banner",
            "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    banner_id = resp.json()["id"]
    resp = client.patch(f"/api/v1/banners/admin/{banner_id}", json={"image_url": None}, headers=headers)
    assert resp.status_code == 422, resp.text


def test_banner_create_rejects_javascript_scheme_image_url(client, db_session):
    token = _staff_token(db_session, phone="+919444500011")
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()
    resp = client.post(
        "/api/v1/banners/admin",
        json={
            "image_url": "javascript:alert(1)", "title": "XSS Attempt",
            "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


def test_banner_update_partial_tz_aware_date_over_http_does_not_500(client, db_session):
    """The admin editor's own request shape — reproduced at the HTTP
    boundary rather than the service layer, since this is exactly what
    a pentest pass sent with a real client."""
    token = _staff_token(db_session, phone="+919444500012")
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()
    resp = client.post(
        "/api/v1/banners/admin",
        json={
            "image_url": "https://example.com/b.jpg", "title": "TZ Test",
            "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    banner_id = resp.json()["id"]

    tz_aware_end = (now.replace(tzinfo=UTC) + timedelta(days=5)).isoformat().replace("+00:00", "Z")
    resp = client.patch(f"/api/v1/banners/admin/{banner_id}", json={"end_date": tz_aware_end}, headers=headers)
    assert resp.status_code == 200, resp.text


# --- Pentest follow-up: contact inbox pagination + unread count -----------


def test_contact_admin_list_pagination_and_unread_count_over_http(client, db_session):
    for i in range(3):
        resp = client.post(
            "/api/v1/contact",
            json={"name": f"User {i}", "email": f"user{i}@example.com", "message": f"msg-{i}"},
        )
        assert resp.status_code == 201, resp.text

    token = _staff_token(db_session, phone="+919444500013")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/contact/admin", params={"limit": 2, "offset": 0}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 2

    resp = client.get("/api/v1/contact/admin/unread-count", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["unread_count"] == 3


# --- Audit module pentest, round 2: delete audits now snapshot what was ----
# --- actually removed -------------------------------------------------------


def test_banner_delete_audit_records_before_snapshot(client, db_session):
    """A pentest pass found this recorded only the deleted banner's id —
    with the row gone, there was no way to see afterwards what it was."""
    token = _staff_token(db_session, phone="+919444500030")
    headers = {"Authorization": f"Bearer {token}"}
    now = utcnow()

    resp = client.post(
        "/api/v1/banners/admin",
        json={
            "image_url": "https://example.com/deleted-banner.jpg", "title": "About To Be Deleted",
            "start_date": (now - timedelta(days=1)).isoformat(), "end_date": (now + timedelta(days=1)).isoformat(),
        },
        headers=headers,
    )
    banner_id = resp.json()["id"]

    resp = client.delete(f"/api/v1/banners/admin/{banner_id}", headers=headers)
    assert resp.status_code == 204, resp.text

    from app.modules.audit.models import AuditLog

    row = db_session.query(AuditLog).filter_by(entity_type="banner", action="banner.delete", entity_id=banner_id).one()
    assert row.before_value_json is not None
    assert "About To Be Deleted" in row.before_value_json


def test_contact_message_delete_audit_records_before_snapshot(client, db_session):
    resp = client.post(
        "/api/v1/contact",
        json={"name": "Deleted Sender", "email": "deleted-sender@example.com", "message": "Please delete this."},
    )
    message_id = resp.json()["id"]

    token = _staff_token(db_session, phone="+919444500031")
    headers = {"Authorization": f"Bearer {token}"}
    resp = client.delete(f"/api/v1/contact/admin/{message_id}", headers=headers)
    assert resp.status_code == 204, resp.text

    from app.modules.audit.models import AuditLog

    row = (
        db_session.query(AuditLog)
        .filter_by(entity_type="contact_message", action="contact_message.delete", entity_id=message_id)
        .one()
    )
    assert row.before_value_json is not None
    assert "Deleted Sender" in row.before_value_json
