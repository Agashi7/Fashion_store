"""F19: the storefront's Contact Us submission form (public POST /contact)
and the staff-facing inbox (require_any_staff, same access level as
banners/policy pages — "day-to-day content upkeep").
"""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.cms import service
from app.modules.cms.schemas import ContactMessageIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, phone="+919444500002") -> str:
    staff = Staff(name="Content Editor", phone=phone, password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")


def test_submit_contact_message_creates_unread_row(db_session):
    payload = ContactMessageIn(name="Amelia Watson", email="amelia@example.com", phone="+919876500010", message="Do you ship to Kerala?")
    message = service.submit_contact_message(db_session, payload)
    assert message.id
    assert message.is_read is False
    assert message.message == "Do you ship to Kerala?"


def test_contact_rate_limit_max_5_per_email_per_hour(db_session):
    import pytest
    from fastapi import HTTPException

    for _ in range(5):
        service.submit_contact_message(
            db_session,
            ContactMessageIn(name="Repeat Sender", email="spammy@example.com", message="hi"),
        )
    with pytest.raises(HTTPException) as exc_info:
        service.submit_contact_message(
            db_session, ContactMessageIn(name="Repeat Sender", email="spammy@example.com", message="hi again")
        )
    assert exc_info.value.status_code == 429


def test_submit_contact_message_via_http(client):
    resp = client.post(
        "/api/v1/contact",
        json={"name": "Amelia Watson", "email": "amelia2@example.com", "message": "Do you have this saree in blue?"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["is_read"] is False
    assert body["phone"] is None


def test_submit_contact_message_rejects_invalid_email(client):
    resp = client.post("/api/v1/contact", json={"name": "Test", "email": "not-an-email", "message": "hi"})
    assert resp.status_code == 422


def test_admin_list_and_mark_read_and_delete(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/contact", json={"name": "Priya", "email": "priya@example.com", "message": "Return policy question"}
    )
    message_id = resp.json()["id"]

    resp = client.get("/api/v1/contact/admin", headers=headers)
    assert resp.status_code == 200, resp.text
    assert any(m["id"] == message_id for m in resp.json())

    resp = client.patch(f"/api/v1/contact/admin/{message_id}", json={"is_read": True}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["is_read"] is True

    resp = client.delete(f"/api/v1/contact/admin/{message_id}", headers=headers)
    assert resp.status_code == 204

    resp = client.get("/api/v1/contact/admin", headers=headers)
    assert not any(m["id"] == message_id for m in resp.json())


def test_admin_contact_endpoints_require_staff_auth(client):
    resp = client.get("/api/v1/contact/admin")
    assert resp.status_code == 401
