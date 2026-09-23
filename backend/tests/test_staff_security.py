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
