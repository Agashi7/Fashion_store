"""Admin audit log router — F33 redesign's new stats/facets endpoints and
the list endpoint's new `action` filter. Existing coverage exercised
`record_audit()` only indirectly (test_admin_orders.py); this file
exercises `/audit-log` itself.
"""
from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.audit.service import record_audit
from app.modules.staff.models import Staff, StaffRole


def _staff(db_session, role=StaffRole.OWNER, phone="+919222200099") -> Staff:
    staff = Staff(name="Owner Two", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff


def _token(staff: Staff) -> str:
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=staff.role.value)


def test_stats_counts_are_real(client, db_session):
    owner = _staff(db_session)
    headers = {"Authorization": f"Bearer {_token(owner)}"}

    record_audit(db_session, staff=owner, action="coupon.create", entity_type="coupon", entity_id="c1", after={"code": "X"})
    record_audit(db_session, staff=owner, action="banner.delete", entity_type="banner", entity_id="b1")
    record_audit(db_session, staff=owner, action="cms_page.delete", entity_type="cms_page", entity_id="p1")
    db_session.commit()

    resp = client.get("/api/v1/audit-log/stats", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["total_logs"] == 3
    assert body["today_logs"] == 3
    assert body["delete_operations"] == 2  # only the two `.delete` actions, not the create
    assert body["active_users_7d"] == 1  # one distinct staff_id


def test_stats_has_no_fabricated_failed_operations_field(client, db_session):
    owner = _staff(db_session)
    headers = {"Authorization": f"Bearer {_token(owner)}"}

    resp = client.get("/api/v1/audit-log/stats", headers=headers)
    assert resp.status_code == 200
    assert "failed_operations" not in resp.json()  # no such concept exists — never invented


def test_facets_reflect_real_distinct_values(client, db_session):
    owner = _staff(db_session)
    headers = {"Authorization": f"Bearer {_token(owner)}"}

    record_audit(db_session, staff=owner, action="coupon.create", entity_type="coupon", entity_id="c1")
    record_audit(db_session, staff=owner, action="coupon.update", entity_type="coupon", entity_id="c1")
    record_audit(db_session, staff=owner, action="banner.create", entity_type="banner", entity_id="b1")
    db_session.commit()

    resp = client.get("/api/v1/audit-log/facets", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert sorted(body["entity_types"]) == ["banner", "coupon"]
    assert sorted(body["actions"]) == ["banner.create", "coupon.create", "coupon.update"]


def test_list_filters_by_action(client, db_session):
    owner = _staff(db_session)
    headers = {"Authorization": f"Bearer {_token(owner)}"}

    record_audit(db_session, staff=owner, action="coupon.create", entity_type="coupon", entity_id="c1")
    record_audit(db_session, staff=owner, action="coupon.update", entity_type="coupon", entity_id="c1")
    db_session.commit()

    resp = client.get("/api/v1/audit-log", params={"action": "coupon.update"}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["action"] == "coupon.update"


def test_stats_and_facets_are_owner_only(client, db_session):
    staff = _staff(db_session, role=StaffRole.STAFF, phone="+919222200100")
    headers = {"Authorization": f"Bearer {_token(staff)}"}

    assert client.get("/api/v1/audit-log/stats", headers=headers).status_code == 403
    assert client.get("/api/v1/audit-log/facets", headers=headers).status_code == 403
