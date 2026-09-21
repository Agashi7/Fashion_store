"""Regression tests for a real pentest pass against the customers module.
Each test pins one finding from that pass — see frontend/README.md's
Phase F42 notes for the full write-up of how each was found and proven
exploitable before being fixed here.
"""
import pytest
from fastapi import HTTPException

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.customers import service as customer_service
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.STAFF) -> str:
    staff = Staff(name="Pentest Staff", phone="+919000000299", password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _customer_token(customer: Customer) -> str:
    return create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)


# --- HIGH: no throttle on password login ------------------------------------


def test_login_rate_limit_blocks_after_max_attempts(client, db_session):
    """The exploit as actually run: 15 wrong passwords against a real
    account in a row, all cleanly rejected with no lockout, then the
    16th (correct) attempt still logged straight in. Must now 429
    before the 6th attempt even checks the password."""
    customer = Customer(
        name="Victim", email="victim-login@example.com", phone="+919000000401",
        password_hash=hash_password("realpassword123"), is_guest=False, is_verified=True,
    )
    db_session.add(customer)
    db_session.commit()

    for _ in range(5):
        resp = client.post(
            "/api/v1/customers/login",
            json={"email": "victim-login@example.com", "password": "wrong-guess"},
        )
        assert resp.status_code == 401

    resp = client.post(
        "/api/v1/customers/login",
        json={"email": "victim-login@example.com", "password": "realpassword123"},
    )
    assert resp.status_code == 429


def test_login_rate_limit_is_keyed_per_email():
    for _ in range(5):
        customer_service._check_and_bump_login_rate_limit("first@example.com")
    with pytest.raises(HTTPException) as exc_info:
        customer_service._check_and_bump_login_rate_limit("first@example.com")
    assert exc_info.value.status_code == 429

    # A different email has its own, untouched budget.
    customer_service._check_and_bump_login_rate_limit("second@example.com")


def test_login_rate_limit_resets_on_successful_login(client, db_session):
    """A follow-up pass found the limiter never cleared on success — a
    real user logging in 6 times in 10 minutes (several devices, a
    flaky network retry, ...) would get locked out of their own,
    correctly-typed password. The budget exists to stop guessing, so a
    successful login should free it up again."""
    customer = Customer(
        name="Regular", email="regular-login@example.com", phone="+919000000499",
        password_hash=hash_password("realpassword123"), is_guest=False, is_verified=True,
    )
    db_session.add(customer)
    db_session.commit()

    for _ in range(4):
        resp = client.post(
            "/api/v1/customers/login",
            json={"email": "regular-login@example.com", "password": "realpassword123"},
        )
        assert resp.status_code == 200

    # A 5th and 6th successful login would have tripped a limiter that
    # never resets (5 max per window) — both must still succeed.
    for _ in range(2):
        resp = client.post(
            "/api/v1/customers/login",
            json={"email": "regular-login@example.com", "password": "realpassword123"},
        )
        assert resp.status_code == 200


# --- HIGH: OTP rate limiting was bypassable via phone-string formatting -----


def test_normalize_phone_collapses_format_variants_to_the_same_string():
    """The exploit as actually run: "+919000000501" hit its 3-per-10-min
    cap on the 4th request, but "919000000501", "9000000501", and
    "+919000000501" with a stray leading/trailing space each sailed
    through as fresh, unrelated rate-limit budgets — all four are the
    same real WhatsApp recipient."""
    canonical = "+919000000501"
    assert customer_service.normalize_phone("+919000000501") == canonical
    assert customer_service.normalize_phone("919000000501") == canonical
    assert customer_service.normalize_phone("9000000501") == canonical
    assert customer_service.normalize_phone(" +919000000501") == canonical
    assert customer_service.normalize_phone("+919000000501 ") == canonical


def test_normalize_phone_does_not_pass_through_unicode_digits():
    """A follow-up pentest pass found the first fix's own bug: `\\D`
    runs in unicode mode, so it left non-ASCII decimal digits (Arabic-
    Indic, Bengali, ...) untouched — each unicode spelling of the same
    real number normalized to a *different* string, reopening the exact
    rate-limit-bypass/identity-fragmentation bug the fix was meant to
    close. Every non-ASCII-digit input must collapse away rather than
    survive into the "canonical" phone string."""
    canonical = "+919000000501"
    arabic_indic = "٩٠٠٠٠٠٠٥٠١"  # 9000000501
    bengali = "৯০০০০০০৫০১"  # 9000000501
    assert customer_service.normalize_phone(arabic_indic) != canonical
    assert customer_service.normalize_phone(bengali) != canonical
    assert customer_service.normalize_phone("+91900000050١") != canonical
    for c in customer_service.normalize_phone(arabic_indic):
        assert c in "+0123456789"


def test_otp_rate_limit_cannot_be_bypassed_by_phone_formatting(db_session):
    customer_service.request_otp(db_session, phone="+919000000601")
    customer_service.request_otp(db_session, phone="919000000601")  # same real number, no plus
    customer_service.request_otp(db_session, phone=" 9000000601")  # same number, no country code + a space

    with pytest.raises(HTTPException) as exc_info:
        customer_service.request_otp(db_session, phone="9000000601")
    assert exc_info.value.status_code == 429


def test_otp_verify_and_request_agree_on_the_same_normalized_phone(db_session):
    """A guest checkout using "9000000602" and a later OTP request typed
    as "+919000000602" must resolve to the same Customer row — otherwise
    the "a verified OTP claims your guest order history" design silently
    breaks whenever the two flows spell the number differently."""
    guest = customer_service.get_or_create_guest_customer(db_session, phone="9000000602")
    otp = customer_service.request_otp(db_session, phone="+919000000602")
    verified = customer_service.verify_otp(db_session, phone=" +919000000602 ".strip(), otp=otp)
    assert verified.id == guest.id
    assert verified.phone == "+919000000602"


# --- MEDIUM: an over-length field crashed with a raw 500 --------------------


def test_overlong_register_phone_rejected_cleanly_not_a_500(client, db_session):
    """`customers.phone` is String(20); a 5000-char phone used to bypass
    Pydantic (no `max_length`) and hit the DB's own length constraint,
    surfacing as an unhandled 500 instead of a 422."""
    resp = client.post(
        "/api/v1/customers/register",
        json={"name": "X", "email": "overlong-phone@example.com", "phone": "9" * 5000, "password": "password123"},
    )
    assert resp.status_code == 422
    assert db_session.query(Customer).filter(Customer.email == "overlong-phone@example.com").first() is None


def test_overlong_register_name_rejected_cleanly_not_a_500(client, db_session):
    resp = client.post(
        "/api/v1/customers/register",
        json={
            "name": "A" * 5000, "email": "overlong-name@example.com", "phone": "+919000000701",
            "password": "password123",
        },
    )
    assert resp.status_code == 422
    assert db_session.query(Customer).filter(Customer.email == "overlong-name@example.com").first() is None


def test_overlong_address_field_rejected_cleanly_not_a_500(client, db_session):
    """`addresses.line1` is String(300); a 5000-char line1 used to bypass
    Pydantic and hit the DB's own length constraint the same way."""
    customer = Customer(phone="+919000000702", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    token = _customer_token(customer)

    resp = client.post(
        "/api/v1/customers/me/addresses",
        json={"line1": "L" * 5000, "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


# --- MEDIUM: PATCH /me crashed on a duplicate email --------------------------


def test_patch_profile_with_duplicate_email_rejected_cleanly_not_a_500(client, db_session):
    """Setting your own email to one already registered to another
    customer used to hit the unique-constraint IntegrityError and crash
    with a raw 500 instead of a clean 409."""
    taken = Customer(phone="+919000000801", email="taken@example.com", is_guest=False, is_verified=True)
    attacker = Customer(phone="+919000000802", is_guest=False, is_verified=True)
    db_session.add_all([taken, attacker])
    db_session.commit()
    token = _customer_token(attacker)

    resp = client.patch(
        "/api/v1/customers/me", json={"email": "taken@example.com"}, headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 409

    db_session.refresh(attacker)
    assert attacker.email is None  # untouched


def test_patch_profile_own_unchanged_email_is_not_a_conflict(client, db_session):
    customer = Customer(phone="+919000000803", email="me@example.com", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    token = _customer_token(customer)

    resp = client.patch(
        "/api/v1/customers/me", json={"email": "me@example.com", "name": "New Name"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "New Name"


# --- MEDIUM: limit=-1 crashed the admin customer list with a raw 500 --------


def test_admin_customers_endpoint_rejects_negative_limit(client, db_session):
    token = _staff_token(db_session)
    resp = client.get(
        "/api/v1/customers/admin", params={"limit": -1}, headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 422


# --- Sanity: cross-audience tokens and address IDOR stay blocked ------------


def test_staff_token_rejected_on_customer_only_endpoint(client, db_session):
    token = _staff_token(db_session)
    resp = client.get("/api/v1/customers/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_customer_token_rejected_on_admin_endpoint(client, db_session):
    customer = Customer(phone="+919000000901", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    token = _customer_token(customer)
    resp = client.get("/api/v1/customers/admin", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_address_idor_blocked(client, db_session):
    victim = Customer(phone="+919000000902", is_guest=False, is_verified=True)
    attacker = Customer(phone="+919000000903", is_guest=False, is_verified=True)
    db_session.add_all([victim, attacker])
    db_session.commit()
    victim_token = _customer_token(victim)
    attacker_token = _customer_token(attacker)

    resp = client.post(
        "/api/v1/customers/me/addresses",
        json={"line1": "1 Victim St", "city": "Kovilpatti", "state": "Tamil Nadu", "pincode": "628501"},
        headers={"Authorization": f"Bearer {victim_token}"},
    )
    address_id = resp.json()["id"]

    resp = client.patch(
        f"/api/v1/customers/me/addresses/{address_id}",
        json={"line1": "PWNED"},
        headers={"Authorization": f"Bearer {attacker_token}"},
    )
    assert resp.status_code == 404

    resp = client.delete(
        f"/api/v1/customers/me/addresses/{address_id}", headers={"Authorization": f"Bearer {attacker_token}"}
    )
    assert resp.status_code == 404
