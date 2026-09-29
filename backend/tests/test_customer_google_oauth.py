"""F18: Google Sign-In.

Mocks `google.oauth2.id_token.verify_oauth2_token` rather than hitting
real Google infrastructure — same reason the avatar tests mock
`upload_image` (test_customer_avatar.py's own docstring) and F4's
Razorpay tests never call the real gateway: no real OAuth client
configured in this environment.
"""
import pytest
from fastapi import HTTPException

from app.modules.customers import service
from app.modules.customers.models import Customer


def _otp_for(db_session, phone):
    """The real code a shopper would receive on `phone` — completing Google
    sign-up now requires proof of control of the number."""
    return service.request_otp(db_session, phone=phone)


def _mock_verify(monkeypatch, *, email="shopper@example.com", name="Meera Shopper", email_verified=True):
    monkeypatch.setattr(
        service.settings, "GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com", raising=False
    )
    monkeypatch.setattr(
        service.google_id_token,
        "verify_oauth2_token",
        lambda *a, **k: {"email": email, "name": name, "email_verified": email_verified},
    )


def test_google_login_existing_email_logs_in_directly(db_session, monkeypatch):
    _mock_verify(monkeypatch, email="existing@example.com")
    existing = Customer(phone="+919555800001", email="existing@example.com", name="Existing", is_guest=False, is_verified=True)
    db_session.add(existing)
    db_session.commit()

    result = service.google_login(db_session, id_token_str="fake-token")
    assert isinstance(result, Customer)
    assert result.id == existing.id


def test_google_login_unknown_email_returns_signup_token(db_session, monkeypatch):
    _mock_verify(monkeypatch, email="new-shopper@example.com", name="New Shopper")

    result = service.google_login(db_session, id_token_str="fake-token")
    assert isinstance(result, dict)
    assert result["email"] == "new-shopper@example.com"
    assert result["name"] == "New Shopper"
    assert result["signup_token"]


def test_google_login_unverified_email_rejected(db_session, monkeypatch):
    _mock_verify(monkeypatch, email_verified=False)
    with pytest.raises(HTTPException) as exc_info:
        service.google_login(db_session, id_token_str="fake-token")
    assert exc_info.value.status_code == 401


def test_google_login_not_configured_returns_503(db_session, monkeypatch):
    monkeypatch.setattr(service.settings, "GOOGLE_CLIENT_ID", "", raising=False)
    with pytest.raises(HTTPException) as exc_info:
        service.google_login(db_session, id_token_str="fake-token")
    assert exc_info.value.status_code == 503


def test_complete_google_signup_creates_new_customer(db_session, monkeypatch):
    _mock_verify(monkeypatch, email="brand-new@example.com", name="Brand New")
    started = service.google_login(db_session, id_token_str="fake-token")

    customer = service.complete_google_signup(db_session, signup_token=started["signup_token"], phone="+919555800002", otp=_otp_for(db_session, "+919555800002"))
    assert customer.email == "brand-new@example.com"
    assert customer.phone == "+919555800002"
    assert customer.is_guest is False
    assert customer.is_verified is True


def test_complete_google_signup_claims_existing_guest_by_phone(db_session, monkeypatch):
    guest = Customer(phone="+919555800003", is_guest=True, is_verified=False, name="Guest Checkout")
    db_session.add(guest)
    db_session.commit()

    _mock_verify(monkeypatch, email="claim-me@example.com", name="Claim Me")
    started = service.google_login(db_session, id_token_str="fake-token")

    customer = service.complete_google_signup(db_session, signup_token=started["signup_token"], phone="+919555800003", otp=_otp_for(db_session, "+919555800003"))
    assert customer.id == guest.id
    assert customer.email == "claim-me@example.com"
    assert customer.is_guest is False
    assert customer.is_verified is True


def test_complete_google_signup_phone_linked_to_different_account_rejected(db_session, monkeypatch):
    other = Customer(phone="+919555800004", email="someone-else@example.com", is_guest=False, is_verified=True)
    db_session.add(other)
    db_session.commit()

    _mock_verify(monkeypatch, email="different@example.com")
    started = service.google_login(db_session, id_token_str="fake-token")

    with pytest.raises(HTTPException) as exc_info:
        service.complete_google_signup(db_session, signup_token=started["signup_token"], phone="+919555800004", otp=_otp_for(db_session, "+919555800004"))
    assert exc_info.value.status_code == 409


def test_complete_google_signup_expired_token_rejected(db_session):
    with pytest.raises(HTTPException) as exc_info:
        service.complete_google_signup(db_session, signup_token="does-not-exist", phone="+919555800005", otp=_otp_for(db_session, "+919555800005"))
    assert exc_info.value.status_code == 400


def test_complete_google_signup_is_single_use(db_session, monkeypatch):
    _mock_verify(monkeypatch, email="one-shot@example.com")
    started = service.google_login(db_session, id_token_str="fake-token")
    service.complete_google_signup(db_session, signup_token=started["signup_token"], phone="+919555800006", otp=_otp_for(db_session, "+919555800006"))

    with pytest.raises(HTTPException) as exc_info:
        service.complete_google_signup(db_session, signup_token=started["signup_token"], phone="+919555800007", otp=_otp_for(db_session, "+919555800007"))
    assert exc_info.value.status_code == 400


def test_oauth_google_router_end_to_end(client, db_session, monkeypatch):
    _mock_verify(monkeypatch, email="router-test@example.com", name="Router Test")

    resp = client.post("/api/v1/customers/oauth/google", json={"id_token": "fake-token"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "signup_token" in body

    otp = _otp_for(db_session, "+919555800008")
    resp2 = client.post(
        "/api/v1/customers/oauth/google/complete",
        json={"signup_token": body["signup_token"], "phone": "+919555800008", "otp": otp},
    )
    assert resp2.status_code == 201, resp2.text
    tokens = resp2.json()
    assert tokens["access_token"] and tokens["refresh_token"]

    # A second /oauth/google call for the same (now-existing) email logs
    # straight in with real tokens instead of another signup_token.
    resp3 = client.post("/api/v1/customers/oauth/google", json={"id_token": "fake-token"})
    assert resp3.status_code == 200, resp3.text
    assert "access_token" in resp3.json()
