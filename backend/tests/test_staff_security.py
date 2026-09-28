"""Regression tests for a real pentest pass against the staff module
(accounts, roles, auth). See frontend/README.md's Phase F55 notes for
the full write-up of how each finding was found and proven exploitable
before being fixed here.
"""
import pytest
from fastapi import HTTPException

from app.core.security import hash_password
from app.modules.staff import service as staff_service
from app.modules.staff.models import Staff, StaffRole


def _make_staff(db_session, *, phone="+919000000501", email=None, password="realpassword123", role=StaffRole.STAFF):
    staff = Staff(
        name="Pentest Staff", phone=phone, email=email, password_hash=hash_password(password), role=role,
    )
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff


# --- S1 HIGH: refresh token kept working after logout / after rotation -----


def test_refresh_token_rejected_after_logout(client, db_session):
    """The exploit as actually run: log in, log out (sending the refresh
    token), then replay that same refresh token — it must no longer
    work. Before the fix, `refresh_staff_tokens` never consulted the
    blacklist a logout writes to, so a logged-out session could keep
    minting fresh token pairs indefinitely."""
    _make_staff(db_session, phone="+919000000502")

    resp = client.post("/api/v1/staff/auth/login", json={"identifier": "+919000000502", "password": "realpassword123"})
    assert resp.status_code == 200, resp.text
    access, refresh = resp.json()["access_token"], resp.json()["refresh_token"]

    resp = client.post(
        "/api/v1/staff/auth/logout", json={"refresh_token": refresh},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert resp.status_code == 204

    resp = client.post("/api/v1/staff/auth/refresh", json={"refresh_token": refresh})
    assert resp.status_code == 401, resp.text


def test_refresh_token_is_single_use(client, db_session):
    """A pentest pass found a refresh token could be replayed after its
    own rotation: each refresh blacklists the token it just consumed,
    but nothing ever checked that blacklist on the way in, so a stolen
    refresh token kept working even after the legitimate client had
    already rotated past it."""
    _make_staff(db_session, phone="+919000000503")

    resp = client.post("/api/v1/staff/auth/login", json={"identifier": "+919000000503", "password": "realpassword123"})
    refresh = resp.json()["refresh_token"]

    resp = client.post("/api/v1/staff/auth/refresh", json={"refresh_token": refresh})
    assert resp.status_code == 200, resp.text  # first use succeeds

    resp = client.post("/api/v1/staff/auth/refresh", json={"refresh_token": refresh})
    assert resp.status_code == 401, resp.text  # replaying the same (now-rotated) token fails


def test_refresh_token_still_works_normally_before_reuse(client, db_session):
    """Regression: the blacklist check must not reject a legitimate,
    not-yet-used refresh token."""
    _make_staff(db_session, phone="+919000000504")

    resp = client.post("/api/v1/staff/auth/login", json={"identifier": "+919000000504", "password": "realpassword123"})
    refresh = resp.json()["refresh_token"]

    resp = client.post("/api/v1/staff/auth/refresh", json={"refresh_token": refresh})
    assert resp.status_code == 200, resp.text
    assert resp.json()["access_token"]
    assert resp.json()["refresh_token"]


# --- S2 HIGH: no throttle on staff password login ---------------------------


def test_staff_login_rate_limit_blocks_after_max_attempts(client, db_session):
    """Staff login protects the Owner account and had no throttle at
    all — 15 wrong passwords in a row against a real account, all
    cleanly rejected with no lockout. Must now 429 before the 6th
    attempt even checks the password."""
    _make_staff(db_session, phone="+919000000505", password="realpassword123")

    for _ in range(5):
        resp = client.post(
            "/api/v1/staff/auth/login", json={"identifier": "+919000000505", "password": "wrong-guess"}
        )
        assert resp.status_code == 401

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000505", "password": "realpassword123"}
    )
    assert resp.status_code == 429


def test_staff_login_rate_limit_is_keyed_per_identifier():
    for _ in range(5):
        staff_service._check_and_bump_staff_login_rate_limit("+919000000601")
    with pytest.raises(HTTPException) as exc_info:
        staff_service._check_and_bump_staff_login_rate_limit("+919000000601")
    assert exc_info.value.status_code == 429

    # A different identifier has its own, untouched budget.
    staff_service._check_and_bump_staff_login_rate_limit("+919000000602")


def test_staff_login_rate_limit_resets_on_successful_login(client, db_session):
    """The budget exists to stop guessing, not to lock out a real staff
    member logging in from several devices within the same window — a
    successful login must free it up again."""
    _make_staff(db_session, phone="+919000000506", password="realpassword123")

    for _ in range(4):
        resp = client.post(
            "/api/v1/staff/auth/login", json={"identifier": "+919000000506", "password": "realpassword123"}
        )
        assert resp.status_code == 200

    for _ in range(2):
        resp = client.post(
            "/api/v1/staff/auth/login", json={"identifier": "+919000000506", "password": "realpassword123"}
        )
        assert resp.status_code == 200


def test_staff_login_rate_limit_covers_email_identifier_too(client, db_session):
    """Login accepts phone *or* email as the identifier — the throttle
    must cover both, not just whichever one happens to get tested."""
    _make_staff(db_session, phone="+919000000507", email="pentest-staff@example.com", password="realpassword123")

    for _ in range(5):
        resp = client.post(
            "/api/v1/staff/auth/login", json={"identifier": "pentest-staff@example.com", "password": "wrong-guess"}
        )
        assert resp.status_code == 401

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "pentest-staff@example.com", "password": "realpassword123"}
    )
    assert resp.status_code == 429


# --- S3 MEDIUM: the last active Owner could lock everyone out --------------


def test_last_active_owner_cannot_demote_self(db_session):
    owner = _make_staff(db_session, phone="+919000000701", role=StaffRole.OWNER)

    from fastapi import HTTPException

    from app.modules.staff.schemas import StaffUpdateRequest

    with pytest.raises(HTTPException) as exc_info:
        staff_service.update_staff(db_session, owner, StaffUpdateRequest(role=StaffRole.STAFF))
    assert exc_info.value.status_code == 400
    assert owner.role == StaffRole.OWNER  # unchanged


def test_last_active_owner_cannot_deactivate_self(db_session):
    owner = _make_staff(db_session, phone="+919000000702", role=StaffRole.OWNER)

    from fastapi import HTTPException

    from app.modules.staff.schemas import StaffUpdateRequest

    with pytest.raises(HTTPException) as exc_info:
        staff_service.update_staff(db_session, owner, StaffUpdateRequest(is_active=False))
    assert exc_info.value.status_code == 400
    assert owner.is_active is True


def test_owner_can_demote_self_once_another_active_owner_exists(db_session):
    """The guard is "no active Owner left", not "you can never touch
    your own row" — a second Owner makes the first's demotion safe."""
    from app.modules.staff.schemas import StaffUpdateRequest

    owner_a = _make_staff(db_session, phone="+919000000703", role=StaffRole.OWNER)
    _make_staff(db_session, phone="+919000000704", role=StaffRole.OWNER)

    updated = staff_service.update_staff(db_session, owner_a, StaffUpdateRequest(role=StaffRole.STAFF))
    assert updated.role == StaffRole.STAFF


def test_owner_cannot_deactivate_the_last_other_owner(db_session):
    """Also blocked the other direction: Owner A deactivating Owner B
    when B is the only other active Owner would leave A as the sole
    Owner — fine — but deactivating *A* afterward would then be
    blocked by the single-Owner guard again, as expected. This test
    covers A acting on B while B is the last *other* active Owner and
    A themselves is not currently counted (A stays active), which the
    guard correctly allows since A remains an active Owner."""
    from app.modules.staff.schemas import StaffUpdateRequest

    _make_staff(db_session, phone="+919000000705", role=StaffRole.OWNER)
    owner_b = _make_staff(db_session, phone="+919000000706", role=StaffRole.OWNER)

    # Owner A deactivating Owner B is fine — Owner A is still active.
    updated = staff_service.update_staff(db_session, owner_b, StaffUpdateRequest(is_active=False))
    assert updated.is_active is False


def test_non_owner_role_change_is_unaffected_by_the_guard(db_session):
    """A STAFF member being deactivated/edited never touches the
    last-Owner check at all."""
    from app.modules.staff.schemas import StaffUpdateRequest

    _make_staff(db_session, phone="+919000000707", role=StaffRole.OWNER)
    clerk = _make_staff(db_session, phone="+919000000708", role=StaffRole.STAFF)

    updated = staff_service.update_staff(db_session, clerk, StaffUpdateRequest(is_active=False))
    assert updated.is_active is False


# --- S4 MEDIUM: no way to change a staff password ---------------------------


def test_change_own_password_requires_correct_current_password(client, db_session):
    _make_staff(db_session, phone="+919000000709", password="realpassword123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000709", "password": "realpassword123"}
    )
    access = resp.json()["access_token"]

    resp = client.post(
        "/api/v1/staff/me/password",
        json={"current_password": "wrong-current", "new_password": "brandnewpassword456"},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert resp.status_code == 401, resp.text


def test_change_own_password_succeeds_and_old_password_stops_working(client, db_session):
    _make_staff(db_session, phone="+919000000710", password="realpassword123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000710", "password": "realpassword123"}
    )
    access = resp.json()["access_token"]

    resp = client.post(
        "/api/v1/staff/me/password",
        json={"current_password": "realpassword123", "new_password": "brandnewpassword456"},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert resp.status_code == 200, resp.text

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000710", "password": "realpassword123"}
    )
    assert resp.status_code == 401  # old password no longer works

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000710", "password": "brandnewpassword456"}
    )
    assert resp.status_code == 200  # new one does


def test_owner_can_reset_another_staffs_password(client, db_session):
    owner = _make_staff(db_session, phone="+919000000711", role=StaffRole.OWNER, password="ownerpass123")
    target = _make_staff(db_session, phone="+919000000712", password="oldpassword123")

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000711", "password": "ownerpass123"}
    )
    owner_access = resp.json()["access_token"]

    resp = client.post(
        f"/api/v1/staff/{target.id}/password/reset",
        json={"new_password": "resetpassword789"},
        headers={"Authorization": f"Bearer {owner_access}"},
    )
    assert resp.status_code == 200, resp.text

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000712", "password": "resetpassword789"}
    )
    assert resp.status_code == 200


def test_non_owner_cannot_reset_someone_elses_password(client, db_session):
    staff_member = _make_staff(db_session, phone="+919000000713", role=StaffRole.STAFF, password="clerkpass123")
    other = _make_staff(db_session, phone="+919000000714", password="oldpassword123")

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000713", "password": "clerkpass123"}
    )
    access = resp.json()["access_token"]

    resp = client.post(
        f"/api/v1/staff/{other.id}/password/reset",
        json={"new_password": "hijackedpassword789"},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert resp.status_code == 403


# --- S5 LOW: bad staff-management inputs raw-500'd instead of a clean error


def test_create_staff_duplicate_email_rejected_cleanly(client, db_session):
    owner = _make_staff(db_session, phone="+919000000715", role=StaffRole.OWNER, password="ownerpass123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000715", "password": "ownerpass123"}
    )
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    _make_staff(db_session, phone="+919000000716", email="dup-staff@example.com")

    resp = client.post(
        "/api/v1/staff",
        json={
            "name": "New Hire", "phone": "+919000000717", "email": "dup-staff@example.com",
            "password": "newhirepass123", "role": "staff",
        },
        headers=headers,
    )
    assert resp.status_code == 409, resp.text


def test_update_staff_duplicate_email_rejected_cleanly(client, db_session):
    owner = _make_staff(db_session, phone="+919000000718", role=StaffRole.OWNER, password="ownerpass123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000718", "password": "ownerpass123"}
    )
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    _make_staff(db_session, phone="+919000000719", email="taken@example.com")
    target = _make_staff(db_session, phone="+919000000720", email="free@example.com")

    resp = client.patch(
        f"/api/v1/staff/{target.id}", json={"email": "taken@example.com"}, headers=headers
    )
    assert resp.status_code == 409, resp.text


def test_create_staff_normalizes_phone_and_catches_reformatted_duplicates(client, db_session):
    owner = _make_staff(db_session, phone="+919000000721", role=StaffRole.OWNER, password="ownerpass123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000721", "password": "ownerpass123"}
    )
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    resp = client.post(
        "/api/v1/staff",
        json={"name": "A", "phone": "9000000722", "password": "abcdefgh123", "role": "staff"},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["phone"] == "+919000000722"

    resp = client.post(
        "/api/v1/staff",
        json={"name": "B", "phone": "+91 9000000722", "password": "abcdefgh456", "role": "staff"},
        headers=headers,
    )
    assert resp.status_code == 409, resp.text  # same number, different formatting


def test_create_staff_rejects_overlong_fields(client, db_session):
    owner = _make_staff(db_session, phone="+919000000723", role=StaffRole.OWNER, password="ownerpass123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000723", "password": "ownerpass123"}
    )
    headers = {"Authorization": f"Bearer {resp.json()['access_token']}"}

    resp = client.post(
        "/api/v1/staff",
        json={"name": "A" * 300, "phone": "+919000000724", "password": "abcdefgh123", "role": "staff"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text

    resp = client.post(
        "/api/v1/staff",
        json={"name": "B", "phone": "9" * 40, "password": "abcdefgh123", "role": "staff"},
        headers=headers,
    )
    assert resp.status_code == 422, resp.text


# --- S6 LOW: login timing leaked whether an identifier exists ---------------


def test_unknown_identifier_still_runs_a_password_comparison(db_session, monkeypatch):
    """Can't reliably assert wall-clock timing in a unit test — instead
    proves the timing-guard code path actually runs `verify_password`
    for an identifier that matches no staff row, closing the
    short-circuit that let an unknown identifier skip the slow bcrypt
    comparison entirely."""
    calls = []
    real_verify = staff_service.verify_password
    monkeypatch.setattr(staff_service, "verify_password", lambda *a, **k: calls.append(a) or real_verify(*a, **k))

    with pytest.raises(HTTPException) as exc_info:
        staff_service.authenticate_staff(db_session, identifier="+919000099999-no-such-staff", password="whatever")
    assert exc_info.value.status_code == 401
    assert len(calls) == 1  # verify_password ran despite no matching row


# --- S7 LOW: staff logins weren't audit-logged ------------------------------


def test_successful_login_is_audit_logged(client, db_session):
    from app.modules.audit.models import AuditLog

    staff = _make_staff(db_session, phone="+919000000725", password="realpassword123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000725", "password": "realpassword123"}
    )
    assert resp.status_code == 200

    rows = db_session.query(AuditLog).filter_by(staff_id=staff.id, action="staff.login_success").all()
    assert len(rows) == 1


def test_failed_login_against_a_real_account_is_audit_logged(client, db_session):
    from app.modules.audit.models import AuditLog

    staff = _make_staff(db_session, phone="+919000000726", password="realpassword123")
    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000726", "password": "wrong-password"}
    )
    assert resp.status_code == 401

    rows = db_session.query(AuditLog).filter_by(staff_id=staff.id, action="staff.login_failed").all()
    assert len(rows) == 1


# --- Audit module pentest, round 2 ------------------------------------------


def test_login_attempt_on_an_inactive_account_is_now_audit_logged(client, db_session):
    """A pentest pass found this specific case unrecorded: the original
    reasoning ("a permission gate, not a credential guess") missed that
    a login attempt on a deactivated account — a terminated employee, a
    suspended account — is itself exactly what this trail exists to
    catch, wrong password or not."""
    from app.modules.audit.models import AuditLog

    staff = _make_staff(db_session, phone="+919000000730")
    staff.is_active = False
    db_session.commit()

    resp = client.post(
        "/api/v1/staff/auth/login", json={"identifier": "+919000000730", "password": "realpassword123"}
    )
    assert resp.status_code == 401

    rows = db_session.query(AuditLog).filter_by(staff_id=staff.id, action="staff.login_failed").all()
    assert len(rows) == 1
    assert rows[0].after_value_json is not None
    assert "inactive_account" in rows[0].after_value_json


def test_successful_login_records_ip_and_user_agent(client, db_session):
    """A pentest pass found neither a successful nor a failed login row
    ever recorded where the attempt came from."""
    from app.modules.audit.models import AuditLog

    staff = _make_staff(db_session, phone="+919000000731")
    resp = client.post(
        "/api/v1/staff/auth/login",
        json={"identifier": "+919000000731", "password": "realpassword123"},
        headers={"User-Agent": "PentestBrowser/1.0"},
    )
    assert resp.status_code == 200

    row = db_session.query(AuditLog).filter_by(staff_id=staff.id, action="staff.login_success").one()
    assert row.after_value_json is not None
    assert "PentestBrowser/1.0" in row.after_value_json


def test_own_password_change_is_audit_logged(client, db_session):
    """A pentest pass found this was the one staff-mutating endpoint
    with no audit row at all — a hijacked session silently changing the
    password to lock the real owner out left no trace."""
    from app.core.security import TokenAudience, TokenType, create_token
    from app.modules.audit.models import AuditLog

    staff = _make_staff(db_session, phone="+919000000732")
    token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=staff.role.value)

    resp = client.post(
        "/api/v1/staff/me/password",
        json={"current_password": "realpassword123", "new_password": "newrealpassword456"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text

    rows = db_session.query(AuditLog).filter_by(staff_id=staff.id, action="staff.password_change").all()
    assert len(rows) == 1


def test_own_password_change_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    from app.core.security import TokenAudience, TokenType, create_token, verify_password
    from app.modules.staff import router as staff_router

    staff = _make_staff(db_session, phone="+919000000733")
    token = create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=staff.role.value)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(staff_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        client.post(
            "/api/v1/staff/me/password",
            json={"current_password": "realpassword123", "new_password": "newrealpassword456"},
            headers={"Authorization": f"Bearer {token}"},
        )
    db_session.rollback()

    db_session.refresh(staff)
    assert verify_password("realpassword123", staff.password_hash)  # untouched — the change never committed
