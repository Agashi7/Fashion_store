"""HTTP-level tests for WP20's broadcast messaging endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.core.time import utcnow
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.STAFF, phone="+919666900099") -> str:
    staff = Staff(name="Clerk", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _make_customer(db_session, phone="+919666900001", opted_in=True, name=None, phone_verified=True) -> Customer:
    customer = Customer(
        phone=phone, name=name, is_guest=False, is_verified=True, marketing_consent=opted_in,
        phone_verified_at=utcnow() if phone_verified else None,
    )
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def test_broadcast_endpoints_require_auth(client, db_session):
    resp = client.get("/api/v1/marketing/broadcasts")
    assert resp.status_code == 401


def test_staff_role_forbidden_owner_role_allowed(client, db_session):
    staff_token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666900002")
    resp = client.get("/api/v1/marketing/broadcasts", headers={"Authorization": f"Bearer {staff_token}"})
    assert resp.status_code == 403

    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919666900003")
    resp = client.get("/api/v1/marketing/broadcasts", headers={"Authorization": f"Bearer {owner_token}"})
    assert resp.status_code == 200
    assert resp.json() == []


def test_owner_can_create_and_list_broadcast(client, db_session):
    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919666900004")
    headers = {"Authorization": f"Bearer {owner_token}"}

    resp = client.post(
        "/api/v1/marketing/broadcasts", json={"message_template": "festival_sale_announcement"}, headers=headers
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["status"] == "draft"
    assert body["sent_count"] == 0
    assert body["target_count"] is None

    resp = client.get("/api/v1/marketing/broadcasts", headers=headers)
    assert resp.status_code == 200
    assert len(resp.json()) == 1

    resp = client.get(f"/api/v1/marketing/broadcasts/{body['id']}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["id"] == body["id"]


def test_create_broadcast_rejects_bad_template(client, db_session):
    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919666900005")
    headers = {"Authorization": f"Bearer {owner_token}"}

    resp = client.post("/api/v1/marketing/broadcasts", json={"message_template": "not_real"}, headers=headers)
    assert resp.status_code == 400


def test_dispatch_sends_to_opted_in_customers_and_then_conflicts(client, db_session, fake_whatsapp):
    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919666900006")
    headers = {"Authorization": f"Bearer {owner_token}"}
    _make_customer(db_session, phone="+919666900007", opted_in=True, name="Divya")
    _make_customer(db_session, phone="+919666900008", opted_in=False)

    resp = client.post(
        "/api/v1/marketing/broadcasts", json={"message_template": "festival_sale_announcement"}, headers=headers
    )
    broadcast_id = resp.json()["id"]

    resp = client.post(f"/api/v1/marketing/broadcasts/{broadcast_id}/send", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "sent"
    assert resp.json()["sent_count"] == 1
    assert resp.json()["target_count"] == 1  # the one real opted-in customer, not the opted-out one too
    assert len(fake_whatsapp.sent) == 1
    assert fake_whatsapp.sent[0]["params"]["customer_name"] == "Divya"

    # Second dispatch on the same (now-SENT) broadcast is a conflict.
    resp = client.post(f"/api/v1/marketing/broadcasts/{broadcast_id}/send", headers=headers)
    assert resp.status_code == 409
