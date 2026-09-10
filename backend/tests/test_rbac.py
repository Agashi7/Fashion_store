"""RBAC-1/RBAC-3/RBAC-4 — Master Plan §8 priority test targets.

Ref: WP03-T09 (RBAC-4), WP03-T10 (RBAC-1), WP03-T11 (RBAC-3).
"""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.staff.models import Staff, StaffRole


def _create_staff(db_session, *, role=StaffRole.STAFF, phone="+919000000001") -> Staff:
    staff = Staff(name="Test Staff", phone=phone, password_hash=hash_password("password123"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff


def test_RBAC_1_unannotated_login_reachable_but_admin_route_requires_role(client, db_session):
    """An unannotated/insufficient-role request to an Owner-only route
    returns 403, not 200 (RBAC-1)."""
    staff = _create_staff(db_session, role=StaffRole.STAFF)
    token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")

    resp = client.get("/api/v1/settings", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_RBAC_1_owner_route_rejects_missing_token(client):
    resp = client.get("/api/v1/settings")
    assert resp.status_code == 401


def test_RBAC_1_owner_can_access_owner_route(client, db_session):
    staff = _create_staff(db_session, role=StaffRole.OWNER, phone="+919000000002")
    token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="owner")
    resp = client.get("/api/v1/settings", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200


def test_RBAC_4_staff_token_rejected_by_customer_route(client, db_session):
    staff = _create_staff(db_session, phone="+919000000003")
    staff_token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="staff")

    resp = client.get("/api/v1/customers/me", headers={"Authorization": f"Bearer {staff_token}"})
    assert resp.status_code == 401


def test_RBAC_4_customer_token_rejected_by_staff_route(client, db_session):
    from app.modules.customers.models import Customer

    customer = Customer(phone="+919000000004", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)

    customer_token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    resp = client.get("/api/v1/staff/me", headers={"Authorization": f"Bearer {customer_token}"})
    assert resp.status_code == 401


def test_RBAC_3_audit_row_commits_with_mutation(client, db_session):
    owner = _create_staff(db_session, role=StaffRole.OWNER, phone="+919000000005")
    token = create_token(subject=owner.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="owner")

    resp = client.put(
        "/api/v1/settings",
        json={"business_name": "Kovilpatti Textiles"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["business_name"] == "Kovilpatti Textiles"

    from app.modules.audit.models import AuditLog

    rows = db_session.query(AuditLog).filter_by(entity_type="store_settings").all()
    assert len(rows) == 1
    assert rows[0].staff_id == owner.id
    assert rows[0].action == "store_settings.update"
