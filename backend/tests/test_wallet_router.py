"""HTTP-level smoke test for WP13's wallet endpoints."""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole


def _customer_with_token(db_session, phone="+919666700001", wallet_balance=0.0):
    customer = Customer(phone=phone, is_guest=False, is_verified=True, wallet_balance=wallet_balance)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def _staff_token(db_session, role=StaffRole.STAFF, phone="+919666700099") -> str:
    staff = Staff(name="Clerk", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def test_customer_can_view_own_wallet(client, db_session):
    customer, token = _customer_with_token(db_session, wallet_balance=150)
    resp = client.get("/api/v1/wallet", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["balance"] == 150
    assert resp.json()["entries"] == []


def test_wallet_requires_customer_auth(client, db_session):
    resp = client.get("/api/v1/wallet")
    assert resp.status_code == 401


def test_owner_can_adjust_wallet_credit_and_debit(client, db_session):
    customer, _ = _customer_with_token(db_session, phone="+919666700002")
    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919666700003")
    headers = {"Authorization": f"Bearer {owner_token}"}

    resp = client.post(
        f"/api/v1/wallet/admin/customers/{customer.id}/adjust",
        json={"type": "credit", "amount": 300, "reason": "Goodwill gesture"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["balance"] == 300
    assert len(resp.json()["entries"]) == 1

    resp = client.post(
        f"/api/v1/wallet/admin/customers/{customer.id}/adjust",
        json={"type": "debit", "amount": 100, "reason": "Correction"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["balance"] == 200
    assert len(resp.json()["entries"]) == 2


def test_staff_role_cannot_adjust_wallet(client, db_session):
    customer, _ = _customer_with_token(db_session, phone="+919666700004")
    staff_token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666700005")

    resp = client.post(
        f"/api/v1/wallet/admin/customers/{customer.id}/adjust",
        json={"type": "credit", "amount": 100, "reason": "x"},
        headers={"Authorization": f"Bearer {staff_token}"},
    )
    assert resp.status_code == 403


def test_any_staff_can_view_customer_wallet(client, db_session):
    customer, _ = _customer_with_token(db_session, phone="+919666700006", wallet_balance=75)
    staff_token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666700007")

    resp = client.get(
        f"/api/v1/wallet/admin/customers/{customer.id}", headers={"Authorization": f"Bearer {staff_token}"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["balance"] == 75


def test_admin_wallet_view_requires_staff_auth(client, db_session):
    customer, _ = _customer_with_token(db_session, phone="+919666700008")
    resp = client.get(f"/api/v1/wallet/admin/customers/{customer.id}")
    assert resp.status_code == 401


def test_debit_exceeding_balance_returns_400_via_http(client, db_session):
    customer, _ = _customer_with_token(db_session, phone="+919666700009", wallet_balance=50)
    owner_token = _staff_token(db_session, role=StaffRole.OWNER, phone="+919666700010")

    resp = client.post(
        f"/api/v1/wallet/admin/customers/{customer.id}/adjust",
        json={"type": "debit", "amount": 999, "reason": "Too much"},
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert resp.status_code == 400
