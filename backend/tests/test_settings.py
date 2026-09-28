"""Store settings + serviceability — Master Plan WP02-T07/T08 done-when."""
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.settings import service
from app.modules.settings.models import ServiceablePincode, StoreSettings
from app.modules.settings.schemas import BankDetailsIn, ServiceablePincodeIn, StoreSettingsUpdateIn
from app.modules.staff.models import Staff, StaffRole


def _owner_token(db_session, phone="+919555500098") -> str:
    staff = Staff(name="Owner", phone=phone, password_hash=hash_password("x"), role=StaffRole.OWNER)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(
        subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=StaffRole.OWNER.value
    )


def test_single_row_invariant_enforced(db_session):
    service.get_or_create_settings(db_session)
    service.get_or_create_settings(db_session)  # second call must not create a second row
    assert db_session.query(StoreSettings).count() == 1


def test_bank_details_never_returned_unmasked(db_session):
    payload = StoreSettingsUpdateIn(
        bank_details=BankDetailsIn(
            account_holder_name="Kovilpatti Textiles",
            account_number="1234567890123",
            ifsc_code="SBIN0001234",
            bank_name="State Bank of India",
        )
    )
    row = service.update_settings(db_session, payload)
    masked = service.masked_bank_details(row)

    assert masked.account_number_masked == "*********0123"
    assert "1234567890123" not in masked.account_number_masked
    # And the raw column really is encrypted, not plaintext JSON.
    assert "1234567890123" not in row.bank_account_details_encrypted


def test_unknown_pincode_returns_not_serviceable(db_session):
    result = service.check_serviceability(db_session, "999999")
    assert result.serviceable is False
    assert result.message


def test_seeded_pincode_is_serviceable(db_session):
    from app.modules.settings.schemas import ServiceablePincodeIn

    service.create_pincode(db_session, ServiceablePincodeIn(pincode="628501", area_name="Kovilpatti"))
    result = service.check_serviceability(db_session, "628501")
    assert result.serviceable is True
    assert result.cod_enabled is True


def test_store_address_defaults_to_none(db_session):
    row = service.get_or_create_settings(db_session)
    assert row.store_address is None


def test_store_address_roundtrips_via_update(db_session):
    row = service.update_settings(
        db_session, StoreSettingsUpdateIn(store_address="12 Weavers Street, Kovilpatti, Tamil Nadu 628501")
    )
    assert row.store_address == "12 Weavers Street, Kovilpatti, Tamil Nadu 628501"


# --- Audit module pentest, round 2 ------------------------------------------


def test_bank_details_change_leaves_a_masked_trace_in_the_audit_log(client, db_session):
    """A pentest pass found `before` carried the masked bank details
    (via `_to_out`) but `after` dropped the field entirely — a reviewer
    could see the *old* masked account but nothing showed a change had
    even happened, let alone to what. The raw account number must never
    reach the audit log either way."""
    token = _owner_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.put(
        "/api/v1/settings",
        json={
            "bank_details": {
                "account_holder_name": "Kovilpatti Textiles", "account_number": "1234567890123",
                "ifsc_code": "SBIN0001234", "bank_name": "State Bank of India",
            }
        },
        headers=headers,
    )
    assert resp.status_code == 200, resp.text

    from app.modules.audit.models import AuditLog

    row = (
        db_session.query(AuditLog)
        .filter_by(entity_type="store_settings", action="store_settings.update")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert row is not None
    assert "1234567890123" not in row.after_value_json  # never the raw account number
    assert "*********0123" in row.after_value_json  # the same masked shape `before` uses


def test_pincode_update_audit_records_before_snapshot(client, db_session):
    from app.modules.settings.schemas import ServiceablePincodeIn

    token = _owner_token(db_session, phone="+919555500100")
    headers = {"Authorization": f"Bearer {token}"}
    row = service.create_pincode(db_session, ServiceablePincodeIn(pincode="628601", cod_enabled=True))
    db_session.commit()

    resp = client.patch(f"/api/v1/settings/pincodes/{row.id}", json={"cod_enabled": False}, headers=headers)
    assert resp.status_code == 200, resp.text

    from app.modules.audit.models import AuditLog

    audit_row = db_session.query(AuditLog).filter_by(entity_type="serviceable_pincode", action="pincode.update").one()
    assert audit_row.before_value_json is not None
    assert '"cod_enabled": true' in audit_row.before_value_json


def test_public_settings_endpoint_omits_sensitive_fields(client):
    resp = client.get("/api/v1/settings/public")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body.keys()) == {"business_name", "store_address"}


def test_public_settings_endpoint_reflects_saved_address(client, db_session):
    service.update_settings(db_session, StoreSettingsUpdateIn(store_address="123 Test Street"))
    resp = client.get("/api/v1/settings/public")
    assert resp.json()["store_address"] == "123 Test Street"


# --- Medium (pentest follow-up): negative rate/amount settings rejected ---


def test_negative_tax_rate_is_rejected():
    """A pentest pass found this had no lower bound: -50 *reduced* an
    order's total instead of taxing it."""
    with pytest.raises(ValidationError):
        StoreSettingsUpdateIn(default_tax_rate_percent=-50)


def test_tax_rate_of_100_is_rejected():
    """The column is `Numeric(4, 2)` (settings/models.py) — a value of
    exactly 100.00 overflows it at the database level, so the upper
    bound is capped just under it."""
    with pytest.raises(ValidationError):
        StoreSettingsUpdateIn(default_tax_rate_percent=100)


def test_negative_cod_token_advance_amount_is_rejected():
    """A pentest pass found this had no lower bound: -50 reached
    `min(cod_token_advance_amount, payable_total)` unclamped in
    orders/service.py::place_order, creating a negative-amount Payment
    row and passing -5000 paise to the gateway."""
    with pytest.raises(ValidationError):
        StoreSettingsUpdateIn(cod_token_advance_amount=-50)


def test_zero_cod_token_advance_amount_is_rejected():
    with pytest.raises(ValidationError):
        StoreSettingsUpdateIn(cod_token_advance_amount=0)


# --- Medium (pentest follow-up): cancellation cutoff status must be one --
# --- of the forward-sequence statuses cancellation is actually measured --
# --- against, not silently ignored -----------------------------------------


@pytest.mark.parametrize("bad_value", ["returned", "cancelled", "not-a-real-status"])
def test_cancellation_cutoff_status_rejects_non_forward_sequence_values(bad_value):
    """A pentest pass found `returned`, `cancelled`, and outright invalid
    strings were all accepted and saved here, but
    orders/service.py::self_service_cancel's own `_FORWARD_SEQUENCE`
    doesn't include CANCELLED/RETURNED at all — any of these silently
    fell back to the default "packed" cutoff at cancellation time
    instead, so the owner's actually-saved setting was quietly ignored."""
    with pytest.raises(ValidationError):
        StoreSettingsUpdateIn(cancellation_cutoff_status=bad_value)


def test_cancellation_cutoff_status_accepts_a_valid_forward_sequence_value():
    payload = StoreSettingsUpdateIn(cancellation_cutoff_status="shipped")
    assert payload.cancellation_cutoff_status == "shipped"


# --- Low (pentest follow-up): null for a NOT NULL-backed field must be ---
# --- a validation error, not a raw 500 from the database's own -----------
# --- constraint --------------------------------------------------------


@pytest.mark.parametrize("field", ["business_name", "home_state", "return_window_days"])
def test_null_for_a_required_field_is_rejected_at_the_schema_layer(field):
    """A pentest pass found sending JSON `null` for `business_name`,
    `home_state`, or `return_window_days` returned a raw 500: these back
    NOT NULL columns (settings/models.py), and `exclude_unset=True`
    (settings/service.py::update_settings) only drops an *omitted*
    field — an explicit null still reached `setattr()` and then
    Postgres's own NOT NULL constraint as an uncaught IntegrityError."""
    with pytest.raises(ValidationError):
        StoreSettingsUpdateIn.model_validate({field: None})


def test_omitting_a_required_field_entirely_is_still_fine():
    payload = StoreSettingsUpdateIn.model_validate({"store_address": "123 Test Street"})
    assert "business_name" not in payload.model_fields_set


def test_null_required_fields_return_a_validation_error_not_a_500_over_http(client, db_session):
    owner_token = _owner_token(db_session)
    for field in ("business_name", "home_state", "return_window_days"):
        resp = client.put(
            "/api/v1/settings", json={field: None}, headers={"Authorization": f"Bearer {owner_token}"}
        )
        assert resp.status_code == 422, f"{field}: got {resp.status_code}, {resp.text}"


# --- Low (pentest follow-up): pincode format + delivery estimate must be -
# --- validated, not just length-checked -----------------------------------


def test_non_digit_pincode_is_rejected():
    """A pentest pass found "ABCDEF" (six characters, so it already
    passed the length-only check) was saved and then publicly reported
    serviceable by GET /pincodes/{pincode}/serviceability — a real
    Indian PIN code is always six digits."""
    with pytest.raises(ValidationError):
        ServiceablePincodeIn(pincode="ABCDEF")


def test_negative_standard_delivery_days_is_rejected():
    with pytest.raises(ValidationError):
        ServiceablePincodeIn(pincode="628501", standard_delivery_days=-365)


# --- Medium (pentest follow-up): a settings/pincode change must not ------
# --- persist if the audit-log write that's supposed to accompany it ------
# --- fails ------------------------------------------------------------


def test_settings_change_does_not_persist_if_audit_logging_fails(client, db_session, monkeypatch):
    """A pentest pass found `update_settings` committed on its own,
    before the router's own audit_log write: a simulated audit failure
    still returned a 500, but the settings change was already durably
    saved with no audit record for it at all. `db_session.rollback()`
    below simulates the real request lifecycle — the request-scoped
    session is rolled back when torn down after an unhandled exception
    (app/db/session.py::get_db's own `finally: db.close()`), which the
    shared test session doesn't do on its own."""
    original_name = service.get_or_create_settings(db_session).business_name
    owner_token = _owner_token(db_session)

    from app.modules.settings import router as settings_router

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(settings_router, "record_audit", _boom)

    # TestClient re-raises an in-app exception into the test by default
    # (rather than returning the 500 its own registered handler would
    # produce for a real client) — exactly what would let this test
    # observe the exact same uncaught RuntimeError the pentest report
    # describes reaching the caller as a 500.
    with pytest.raises(RuntimeError):
        client.put(
            "/api/v1/settings",
            json={"business_name": "Should Not Persist"},
            headers={"Authorization": f"Bearer {owner_token}"},
        )
    db_session.rollback()

    reloaded = service.get_or_create_settings(db_session)
    assert reloaded.business_name == original_name


def test_pincode_creation_does_not_persist_if_audit_logging_fails(monkeypatch):
    """Same scenario as the settings test above, but for `create_pincode`
    specifically — the one path (finding #9's own fix) that wraps its
    insert in `db.begin_nested()` (a SAVEPOINT). Uses its own isolated
    engine rather than the shared `db_engine`/`db_session` fixtures:
    pysqlite's own DBAPI driver runs implicit transaction management
    underneath SQLAlchemy's that — without a SQLAlchemy-documented
    per-engine workaround this project doesn't otherwise need — leaves a
    *released* (successful, no exception) SAVEPOINT durable across a
    later plain `db.rollback()` on SQLite only; Postgres (what the app
    actually runs on) has no such quirk. Applying that workaround here,
    locally, avoids widening it onto the shared test engine, which
    changes autocommit timing broadly enough to break unrelated tests
    (Celery's `task_always_eager` sharing the same engine across
    sessions, mainly)."""
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker

    from app.db.base_all import Base
    from app.modules.settings import router as settings_router
    from app.modules.staff.models import Staff, StaffRole
    from app.core.security import hash_password

    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _do_connect(dbapi_connection, connection_record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _do_begin(conn):
        conn.exec_driver_sql("BEGIN")

    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()

    owner = Staff(name="Owner", phone="+919555500097", password_hash=hash_password("x"), role=StaffRole.OWNER)
    db.add(owner)
    db.commit()
    db.refresh(owner)

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(settings_router, "record_audit", _boom)

    with pytest.raises(RuntimeError):
        settings_router.create_pincode(ServiceablePincodeIn(pincode="628599"), db=db, acting_staff=owner)
    db.rollback()

    count = db.query(ServiceablePincode).filter_by(pincode="628599").count()
    assert count == 0
    db.close()
    Base.metadata.drop_all(engine)


# --- Low (pentest follow-up): a concurrent duplicate pincode submission --
# --- must be a clean 409, not an unhandled database error ----------------


def test_concurrent_duplicate_pincode_creation_is_a_clean_409_not_a_crash(db_session, db_engine, monkeypatch):
    """A pentest pass found two simultaneous submissions for the same
    pincode both pass the "does this already exist?" pre-check (a plain
    SELECT-then-INSERT race) and both attempt the insert — the loser hit
    the column's own DB-level UNIQUE constraint as a raw, uncaught
    IntegrityError instead of a clean 409.

    Simulated with a genuinely separate session (same technique as
    compliance/test_compliance.py's own concurrent-request-race test):
    the "concurrent" submission commits on its own connection right
    after this call's own existence check already ran (and correctly
    saw nothing) but before this call's own insert — the exact
    interleaving two real concurrent requests would race into."""
    from sqlalchemy.orm import sessionmaker

    real_execute = db_session.execute
    calls = {"n": 0}

    def racing_execute(stmt, *args, **kwargs):
        calls["n"] += 1
        result = real_execute(stmt, *args, **kwargs)
        if calls["n"] == 1:
            other_session = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)()
            try:
                other_session.add(ServiceablePincode(pincode="628598", area_name="Race"))
                other_session.commit()
            finally:
                other_session.close()
        return result

    monkeypatch.setattr(db_session, "execute", racing_execute)

    with pytest.raises(HTTPException) as exc_info:
        service.create_pincode(db_session, ServiceablePincodeIn(pincode="628598", area_name="Race"))
    assert exc_info.value.status_code == 409

    count = db_session.query(ServiceablePincode).filter_by(pincode="628598").count()
    assert count == 1  # the race resolved to exactly one row, not two and not a crash
