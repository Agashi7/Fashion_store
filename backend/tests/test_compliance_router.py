"""HTTP-level smoke test for WP18's data-request endpoints (Module 5.4)
and the dedicated marketing-consent endpoint (Module 7.3)."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole


def _customer_with_token(db_session, phone="+919555600001"):
    customer = Customer(phone=phone, name="Buyer", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def _staff_token(db_session, role=StaffRole.STAFF, phone="+919555600099") -> str:
    staff = Staff(name="Clerk", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def test_create_and_list_own_data_requests_via_http(client, db_session):
    customer, token = _customer_with_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post("/api/v1/data-requests", json={"type": "export"}, headers=headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "pending"
    assert resp.json()["is_overdue"] is False

    resp = client.get("/api/v1/data-requests", headers=headers)
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 1


def test_data_requests_require_customer_auth(client, db_session):
    resp = client.post("/api/v1/data-requests", json={"type": "export"})
    assert resp.status_code == 401


def test_admin_data_requests_require_owner_not_just_staff(client, db_session):
    staff_token = _staff_token(db_session, role=StaffRole.STAFF)
    resp = client.get("/api/v1/data-requests/admin", headers={"Authorization": f"Bearer {staff_token}"})
    assert resp.status_code == 403


def test_admin_data_requests_require_staff_auth(client, db_session):
    resp = client.get("/api/v1/data-requests/admin")
    assert resp.status_code == 401


def test_owner_export_flow_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919555600002")
    headers = {"Authorization": f"Bearer {token}"}
    resp = client.post("/api/v1/data-requests", json={"type": "export"}, headers=headers)
    request_id = resp.json()["id"]

    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919555600003")
    owner_headers = {"Authorization": f"Bearer {owner_token}"}

    resp = client.get("/api/v1/data-requests/admin", headers=owner_headers)
    assert resp.status_code == 200, resp.text
    assert any(r["id"] == request_id for r in resp.json())

    resp = client.post(f"/api/v1/data-requests/admin/{request_id}/export", headers=owner_headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert body["profile"]["id"] == customer.id


def test_owner_anonymize_flow_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919555600004")
    headers = {"Authorization": f"Bearer {token}"}
    resp = client.post("/api/v1/data-requests", json={"type": "deletion"}, headers=headers)
    request_id = resp.json()["id"]

    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919555600005")
    resp = client.post(
        f"/api/v1/data-requests/admin/{request_id}/anonymize", headers={"Authorization": f"Bearer {owner_token}"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "completed"


def test_owner_reject_flow_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919555600006")
    headers = {"Authorization": f"Bearer {token}"}
    resp = client.post("/api/v1/data-requests", json={"type": "export"}, headers=headers)
    request_id = resp.json()["id"]

    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919555600007")
    resp = client.patch(
        f"/api/v1/data-requests/admin/{request_id}/reject",
        json={"reason": "Duplicate request"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "rejected"


def test_marketing_consent_capture_and_withdrawal_via_http(client, db_session):
    customer, token = _customer_with_token(db_session, phone="+919555600008")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post("/api/v1/customers/me/marketing-consent", json={"opted_in": True}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["marketing_consent"] is True

    resp = client.post("/api/v1/customers/me/marketing-consent", json={"opted_in": False}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["marketing_consent"] is False


def test_profile_update_no_longer_accepts_marketing_consent_field(client, db_session):
    """Module 7.3 — consent is a dedicated action now, not a side effect
    of the generic profile form; an unrecognised field is just ignored
    by pydantic (extra='ignore' default), not an error, but it must not
    change the stored value."""
    customer, token = _customer_with_token(db_session, phone="+919555600009")
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.patch("/api/v1/customers/me", json={"name": "New Name", "marketing_consent": True}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["name"] == "New Name"
    assert resp.json()["marketing_consent"] is False  # untouched — default
