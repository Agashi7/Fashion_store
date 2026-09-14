"""Store settings + serviceability — Master Plan WP02-T07/T08 done-when."""
from app.modules.settings import service
from app.modules.settings.models import StoreSettings
from app.modules.settings.schemas import BankDetailsIn, StoreSettingsUpdateIn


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


def test_public_settings_endpoint_omits_sensitive_fields(client):
    resp = client.get("/api/v1/settings/public")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body.keys()) == {"business_name", "store_address"}


def test_public_settings_endpoint_reflects_saved_address(client, db_session):
    service.update_settings(db_session, StoreSettingsUpdateIn(store_address="123 Test Street"))
    resp = client.get("/api/v1/settings/public")
    assert resp.json()["store_address"] == "123 Test Street"
