"""Store settings + pin-code serviceability.

Ref: Master Plan WP02-T07/T08 — single-row invariant, bank details never
returned unmasked, seed data for Kovilpatti and nearby taluks, unknown
pincode returns not-serviceable.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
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
    """Does not commit — the caller (settings/router.py) pairs this with its
    own audit_log row (RBAC-3 pattern, `app/modules/audit/service.py`).

    A pentest pass found this used to commit on its own: a simulated
    audit-logging failure right after this call still left the settings
    change durably saved, with the HTTP request itself returning a 500
    (the audit failure) — a change with no audit trail for it at all, and
    no sign to the caller that anything had gone wrong with the mutation
    itself. `db.flush()` makes the change visible within this same
    transaction (to this function's own `db.refresh()` below, and to
    `record_audit`'s own inserted row) without committing it — the router
    commits the mutation and its audit row together, or neither.
    """
    settings_row = get_or_create_settings(db)
    data = payload.model_dump(exclude_unset=True, exclude={"bank_details"})
    for field, value in data.items():
        setattr(settings_row, field, value)
    if payload.bank_details is not None:
        settings_row.bank_account_details_encrypted = encrypt_json(payload.bank_details.model_dump())
    db.flush()
    db.refresh(settings_row)
    return settings_row


# --- Serviceable pincodes -------------------------------------------------

def list_pincodes(db: Session) -> list[ServiceablePincode]:
    return list(db.execute(select(ServiceablePincode).order_by(ServiceablePincode.pincode)).scalars().all())


def create_pincode(db: Session, payload: ServiceablePincodeIn) -> ServiceablePincode:
    """Does not commit — see update_settings's own comment on why (same
    RBAC-3 pairing, same pentest finding).

    The existence pre-check below is a fast-path UX nicety, not the real
    guarantee: a pentest pass found two concurrent submissions for the
    same pincode both pass it (a plain SELECT-then-INSERT race) and both
    attempt the insert — the loser hit the column's own DB-level UNIQUE
    constraint (`settings/models.py`) as a raw, uncaught `IntegrityError`
    instead of a clean 409. The real guarantee is that constraint;
    `db.begin_nested()` opens a SAVEPOINT so catching the collision here
    doesn't poison this session's own ambient transaction (same pattern
    as payments/service.py::handle_webhook_event's own webhook dedupe).
    """
    existing = db.execute(
        select(ServiceablePincode).where(ServiceablePincode.pincode == payload.pincode)
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This pincode is already configured")
    row = ServiceablePincode(**payload.model_dump())
    try:
        with db.begin_nested():
            db.add(row)
            db.flush()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, "This pincode is already configured") from None
    db.refresh(row)
    return row


def update_pincode(db: Session, pincode_id: int, payload: ServiceablePincodeUpdateIn) -> ServiceablePincode:
    """Does not commit — see update_settings's own comment on why."""
    row = db.get(ServiceablePincode, pincode_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pincode not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    db.flush()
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
        # A pentest pass found orders/service.py::_check_cod_eligibility
        # had no way to see this pincode-specific override at all — this
        # response never carried it — so a local COD cap below the
        # store-wide one was silently never enforced.
        cod_max_order_value_override=row.cod_max_order_value_override,
    )
