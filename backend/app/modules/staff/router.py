"""Staff auth + staff management.

Route group: `(admin)/` login and `(admin)/staff/` (Reconciled Spec Frontend
route table) — Module 13.1.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError as JWTError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_staff, get_db, require_owner
from app.core.rate_limit import client_ip
from app.core.security import TokenAudience, decode_token
from app.modules.audit.service import record_audit
from app.modules.staff import service
from app.modules.staff.models import Staff
from app.modules.staff.schemas import (
    StaffCreateRequest,
    StaffLoginRequest,
    StaffOut,
    StaffPasswordChangeRequest,
    StaffPasswordResetRequest,
    StaffRefreshRequest,
    StaffTokenResponse,
    StaffUpdateRequest,
)

router = APIRouter(prefix="/staff", tags=["staff"])
_bearer = HTTPBearer(auto_error=False)


@router.post("/auth/login", response_model=StaffTokenResponse)
def login(payload: StaffLoginRequest, request: Request, db: Session = Depends(get_db)) -> StaffTokenResponse:
    staff = service.authenticate_staff(
        db, identifier=payload.identifier, password=payload.password,
        ip=client_ip(request), user_agent=request.headers.get("user-agent"),
    )
    access, refresh = service.issue_staff_tokens(staff)
    return StaffTokenResponse(access_token=access, refresh_token=refresh)


@router.post("/auth/refresh", response_model=StaffTokenResponse)
def refresh(payload: StaffRefreshRequest, db: Session = Depends(get_db)) -> StaffTokenResponse:
    access, refresh_token = service.refresh_staff_tokens(db, refresh_token=payload.refresh_token)
    return StaffTokenResponse(access_token=access, refresh_token=refresh_token)


@router.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    payload: StaffRefreshRequest | None = None,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        access = decode_token(creds.credentials, audience=TokenAudience.STAFF)
    except JWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from None
    refresh_jti, refresh_exp = None, None
    if payload is not None and payload.refresh_token:
        try:
            refresh_decoded = decode_token(payload.refresh_token, audience=TokenAudience.STAFF)
            refresh_jti, refresh_exp = refresh_decoded.jti, refresh_decoded.exp
        except JWTError:
            pass  # already-invalid refresh tokens need no blacklisting
    service.logout_staff(
        access_jti=access.jti, access_exp=access.exp, refresh_jti=refresh_jti, refresh_exp=refresh_exp
    )


@router.get("/me", response_model=StaffOut)
def me(staff: Staff = Depends(get_current_staff)) -> Staff:
    return staff


@router.post("/me/password", response_model=StaffOut)
def change_own_password(
    payload: StaffPasswordChangeRequest,
    db: Session = Depends(get_db),
    staff: Staff = Depends(get_current_staff),
) -> Staff:
    """A pentest pass found no staff member — Owner included — had any
    way to rotate their own password; a leaked one had no fix short of
    the Owner deactivating the whole account."""
    updated = service.change_own_password(
        db, staff, current_password=payload.current_password, new_password=payload.new_password
    )
    # A pentest pass found this was the one staff-mutating endpoint with
    # no audit row — no `before`/`after` password material here, same as
    # reset_staff_password below, only that a change happened and by whom.
    record_audit(db, staff=updated, action="staff.password_change", entity_type="staff", entity_id=updated.id)
    db.commit()
    return updated


@router.post("/{staff_id}/password/reset", response_model=StaffOut)
def reset_staff_password(
    staff_id: str,
    payload: StaffPasswordResetRequest,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
) -> Staff:
    """Owner-only. No `before`/`after` password material in the audit
    row — only that a reset happened, and by whom."""
    target = db.get(Staff, staff_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff member not found")
    updated = service.reset_staff_password(db, target, new_password=payload.new_password)
    record_audit(
        db, staff=acting_staff, action="staff.password_reset", entity_type="staff", entity_id=updated.id
    )
    db.commit()
    db.refresh(updated)
    return updated


@router.get("", response_model=list[StaffOut], dependencies=[Depends(require_owner)])
def list_staff(db: Session = Depends(get_db)) -> list[Staff]:
    return list(db.execute(select(Staff).order_by(Staff.created_at)).scalars().all())


@router.post("", response_model=StaffOut, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreateRequest,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
) -> Staff:
    staff = service.create_staff(db, payload)
    record_audit(
        db,
        staff=acting_staff,
        action="staff.create",
        entity_type="staff",
        entity_id=staff.id,
        after={"name": staff.name, "phone": staff.phone, "role": staff.role.value},
    )
    db.commit()
    db.refresh(staff)
    return staff


@router.patch("/{staff_id}", response_model=StaffOut)
def update_staff(
    staff_id: str,
    payload: StaffUpdateRequest,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
) -> Staff:
    target = db.get(Staff, staff_id)
    if target is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff member not found")
    before = {"name": target.name, "email": target.email, "role": target.role.value, "is_active": target.is_active}
    updated = service.update_staff(db, target, payload)
    record_audit(
        db,
        staff=acting_staff,
        action="staff.update",
        entity_type="staff",
        entity_id=updated.id,
        before=before,
        after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    db.refresh(updated)
    return updated
