"""Store settings + pin-code serviceability endpoints.

Route group: `(admin)/settings/` (Owner-only mutations) plus a public
serviceability check used at checkout Step 1 (Module 2.6).
"""
from fastapi import APIRouter, Depends

from app.api.deps import get_db, require_owner
from app.modules.audit.service import record_audit
from app.modules.settings import service
from app.modules.settings.models import ServiceablePincode
from app.modules.settings.schemas import (
    ServiceabilityCheckOut,
    ServiceablePincodeIn,
    ServiceablePincodeOut,
    ServiceablePincodeUpdateIn,
    StoreContactPublicOut,
    StoreSettingsOut,
    StoreSettingsUpdateIn,
)
from app.modules.staff.models import Staff

router = APIRouter(tags=["settings"])


def _to_out(settings_row) -> StoreSettingsOut:
    return StoreSettingsOut(
        business_name=settings_row.business_name,
        gst_number=settings_row.gst_number,
        home_state=settings_row.home_state,
        store_address=settings_row.store_address,
        bank_details=service.masked_bank_details(settings_row),
        cancellation_cutoff_status=settings_row.cancellation_cutoff_status,
        cod_max_order_value=settings_row.cod_max_order_value,
        cod_token_advance_enabled=settings_row.cod_token_advance_enabled,
        cod_token_advance_amount=settings_row.cod_token_advance_amount,
        reviews_auto_publish=settings_row.reviews_auto_publish,
        return_window_days=settings_row.return_window_days,
        default_tax_rate_percent=float(settings_row.default_tax_rate_percent),
        updated_at=settings_row.updated_at,
    )


@router.get("/settings", response_model=StoreSettingsOut, dependencies=[Depends(require_owner)])
def get_settings(db=Depends(get_db)) -> StoreSettingsOut:
    return _to_out(service.get_or_create_settings(db))


@router.get("/settings/public", response_model=StoreContactPublicOut)
def get_public_store_contact(db=Depends(get_db)) -> StoreContactPublicOut:
    """F19 — the Contact page's address text and its Google Maps embed
    both read this rather than the Owner-only `/settings` (which also
    carries GST and masked bank details)."""
    settings_row = service.get_or_create_settings(db)
    return StoreContactPublicOut(business_name=settings_row.business_name, store_address=settings_row.store_address)


@router.put("/settings", response_model=StoreSettingsOut)
def update_settings(
    payload: StoreSettingsUpdateIn,
    db=Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
) -> StoreSettingsOut:
    before_row = service.get_or_create_settings(db)
    before = _to_out(before_row).model_dump(mode="json")
    updated = service.update_settings(db, payload)
    after = payload.model_dump(exclude_unset=True, exclude={"bank_details"})
    if payload.bank_details is not None:
        # A pentest pass found a changed bank account left no trace at
        # all: `before` already carries the masked bank details (via
        # `_to_out`), but `after` dropped the field entirely — the raw
        # payload has the full, unmasked account number, and that must
        # never reach the audit log. Recording the same masked shape
        # `before` uses (never the raw payload) means a reviewer can see
        # *that* the payout account changed and to which masked number,
        # without this trail ever holding a real account number.
        masked = service.masked_bank_details(updated)
        after["bank_details"] = masked.model_dump(mode="json") if masked is not None else None
    record_audit(
        db,
        staff=acting_staff,
        action="store_settings.update",
        entity_type="store_settings",
        entity_id="1",
        before=before,
        after=after,
    )
    db.commit()
    return _to_out(updated)


@router.get(
    "/settings/pincodes",
    response_model=list[ServiceablePincodeOut],
    dependencies=[Depends(require_owner)],
)
def list_pincodes(db=Depends(get_db)) -> list:
    return service.list_pincodes(db)


@router.post(
    "/settings/pincodes",
    response_model=ServiceablePincodeOut,
    status_code=201,
)
def create_pincode(
    payload: ServiceablePincodeIn,
    db=Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
):
    row = service.create_pincode(db, payload)
    record_audit(
        db, staff=acting_staff, action="pincode.create", entity_type="serviceable_pincode",
        entity_id=str(row.id), after=payload.model_dump(),
    )
    db.commit()
    return row


@router.patch("/settings/pincodes/{pincode_id}", response_model=ServiceablePincodeOut)
def update_pincode(
    pincode_id: int,
    payload: ServiceablePincodeUpdateIn,
    db=Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
):
    before = db.get(ServiceablePincode, pincode_id)
    before_snapshot = (
        {
            "area_name": before.area_name, "is_active": before.is_active, "cod_enabled": before.cod_enabled,
            "cod_max_order_value_override": (
                float(before.cod_max_order_value_override) if before.cod_max_order_value_override is not None else None
            ),
            "standard_delivery_days": before.standard_delivery_days,
        }
        if before is not None else None
    )
    row = service.update_pincode(db, pincode_id, payload)
    record_audit(
        db, staff=acting_staff, action="pincode.update", entity_type="serviceable_pincode",
        entity_id=str(row.id), before=before_snapshot, after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    return row


@router.get("/pincodes/{pincode}/serviceability", response_model=ServiceabilityCheckOut)
def check_serviceability(pincode: str, db=Depends(get_db)) -> ServiceabilityCheckOut:
    """Public — hit live from checkout Step 1 as soon as the pin code is
    entered (Module 2.6)."""
    return service.check_serviceability(db, pincode)
