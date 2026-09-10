"""OTP flow + rate limiting — Master Plan WP03-T12 done-when: "Max 3
OTP/phone/10min enforced"; and IDN-1/IDN-3 (guest-phone reuse / claiming).
"""
from app.modules.customers import service
from app.modules.customers.models import Customer


def test_otp_rate_limit_max_3_per_phone_per_window(db_session):
    phone = "+919876500001"
    service.request_otp(db_session, phone=phone)
    service.request_otp(db_session, phone=phone)
    service.request_otp(db_session, phone=phone)

    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as exc_info:
        service.request_otp(db_session, phone=phone)
    assert exc_info.value.status_code == 429


def test_otp_verify_creates_and_verifies_customer(db_session, monkeypatch):
    phone = "+919876500002"
    otp = service.request_otp(db_session, phone=phone)

    customer = service.verify_otp(db_session, phone=phone, otp=otp)
    assert customer.phone == phone
    assert customer.is_verified is True
    assert customer.is_guest is False


def test_otp_verify_wrong_code_rejected(db_session):
    import pytest
    from fastapi import HTTPException

    phone = "+919876500003"
    service.request_otp(db_session, phone=phone)
    with pytest.raises(HTTPException) as exc_info:
        service.verify_otp(db_session, phone=phone, otp="000000")
    assert exc_info.value.status_code == 400


def test_IDN_1_repeat_guest_phone_reuses_same_customer_row(db_session):
    phone = "+919876500004"
    c1 = service.get_or_create_guest_customer(db_session, phone=phone)
    c2 = service.get_or_create_guest_customer(db_session, phone=phone)
    assert c1.id == c2.id

    count = db_session.query(Customer).filter_by(phone=phone).count()
    assert count == 1


def test_IDN_3_otp_verification_claims_existing_guest_row(db_session):
    """A guest created at checkout who later OTP-verifies the same phone
    number claims that same row rather than getting a second, disconnected
    one — this is what preserves their order history."""
    phone = "+919876500005"
    guest = service.get_or_create_guest_customer(db_session, phone=phone)
    assert guest.is_guest is True
    assert guest.is_verified is False

    otp = service.request_otp(db_session, phone=phone)
    verified = service.verify_otp(db_session, phone=phone, otp=otp)

    assert verified.id == guest.id
    assert verified.is_guest is False
    assert verified.is_verified is True
