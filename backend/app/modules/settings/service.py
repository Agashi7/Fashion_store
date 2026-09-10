"""Store settings + pin-code serviceability.

Ref: Master Plan WP02-T07/T08 — single-row invariant, bank details never
returned unmasked, seed data for Kovilpatti and nearby taluks, unknown
pincode returns not-serviceable.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.encryption import decrypt_json, encrypt_json, mask_account_number
from app.modules.settings.models import ServiceablePincode, StoreSettings
from app.modules.settings.schemas import (
    BankDetailsMaskedOut,
    ServiceabilityCheckOut,
    ServiceablePincodeIn,
    ServiceablePincodeUpdateIn,
    StoreSettingsUpdateIn,
)


def get_or_create_settings(db: Session) -> StoreSettings:
    """Always operates on the single row with id=1. This, plus the DB-level
    CHECK constraint on the model, is the single-row invariant."""
    settings_row = db.get(StoreSettings, 1)
    if settings_row is None:
        settings_row = StoreSettings(id=1)
        db.add(settings_row)
        db.commit()
        db.refresh(settings_row)
    return settings_row


def masked_bank_details(settings_row: StoreSettings) -> BankDetailsMaskedOut | None:
    if not settings_row.bank_account_details_encrypted:
        return None
    data = decrypt_json(settings_row.bank_account_details_encrypted)
    return BankDetailsMaskedOut(
        account_holder_name=data["account_holder_name"],
        account_number_masked=mask_account_number(data["account_number"]),
        ifsc_code=data["ifsc_code"],
        bank_name=data["bank_name"],
    )


def update_settings(db: Session, payload: StoreSettingsUpdateIn) -> StoreSettings:
    settings_row = get_or_create_settings(db)
    data = payload.model_dump(exclude_unset=True, exclude={"bank_details"})
    for field, value in data.items():
        setattr(settings_row, field, value)
    if payload.bank_details is not None:
        settings_row.bank_account_details_encrypted = encrypt_json(payload.bank_details.model_dump())
    db.commit()
    db.refresh(settings_row)
    return settings_row


# --- Serviceable pincodes -------------------------------------------------

def list_pincodes(db: Session) -> list[ServiceablePincode]:
    return list(db.execute(select(ServiceablePincode).order_by(ServiceablePincode.pincode)).scalars().all())


def create_pincode(db: Session, payload: ServiceablePincodeIn) -> ServiceablePincode:
    existing = db.execute(
        select(ServiceablePincode).where(ServiceablePincode.pincode == payload.pincode)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This pincode is already configured")
    row = ServiceablePincode(**payload.model_dump())
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_pincode(db: Session, pincode_id: int, payload: ServiceablePincodeUpdateIn) -> ServiceablePincode:
    row = db.get(ServiceablePincode, pincode_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pincode not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.commit()
    db.refresh(row)
    return row


def check_serviceability(db: Session, pincode: str) -> ServiceabilityCheckOut:
    """Module 2.6 — an unserviceable pincode must block with a clear message
    rather than silently allowing an unfulfillable order (COD-3)."""
    row = db.execute(
        select(ServiceablePincode).where(ServiceablePincode.pincode == pincode, ServiceablePincode.is_active.is_(True))
    ).scalar_one_or_none()
    if row is None:
        return ServiceabilityCheckOut(
            serviceable=False,
            message="Sorry, we don't currently deliver to this pincode.",
        )
    return ServiceabilityCheckOut(
        serviceable=True,
        cod_enabled=row.cod_enabled,
        standard_delivery_days=row.standard_delivery_days,
    )
