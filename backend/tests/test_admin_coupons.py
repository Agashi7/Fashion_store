"""Admin coupon list/create — real `created_at` exposure (F28 admin
Coupons redesign). Prior coverage (test_coupons.py) is all
service-level CPN-1..4 discount-eligibility behavior; this file is the
first to exercise the `/coupons` router responses themselves.
"""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.STAFF, phone="+919222200098") -> str:
    staff = Staff(name="Marketer", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def test_create_coupon_response_includes_created_at(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post(
        "/api/v1/coupons",
        json={"code": "WELCOME50", "discount_type": "flat", "value": 50, "per_user_limit": 1},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["code"] == "WELCOME50"
    assert "created_at" in body and body["created_at"]


def test_list_coupons_includes_created_at_and_is_newest_first(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    client.post("/api/v1/coupons", json={"code": "FIRST10", "discount_type": "percent", "value": 10}, headers=headers)
    client.post("/api/v1/coupons", json={"code": "SECOND10", "discount_type": "percent", "value": 10}, headers=headers)

    resp = client.get("/api/v1/coupons", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    codes = [c["code"] for c in body]
    assert codes.index("SECOND10") < codes.index("FIRST10")
    assert all("created_at" in c and c["created_at"] for c in body)
