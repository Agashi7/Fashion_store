"""Read-only audit trail — Owner-only (Reconciled Spec route
`(admin)/audit-log/`, Module 13.2)."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_owner
from app.core.time import ist_date_to_utc_bounds
from app.modules.audit import service
from app.modules.audit.models import AuditLog
from app.modules.audit.schemas import AuditLogFacetsOut, AuditLogOut, AuditLogStatsOut

router = APIRouter(prefix="/audit-log", tags=["audit"])


@router.get("", response_model=list[AuditLogOut], dependencies=[Depends(require_owner)])
def list_audit_log(
    db: Session = Depends(get_db),
    entity_type: str | None = Query(default=None),
    entity_id: str | None = Query(default=None),
    action: str | None = Query(default=None),
    # A pentest pass found no way to narrow an investigation to one
    # staff member or a date range at all — a search for what someone
    # did last month had to be done by eye across whatever the fetch
    # cap below happened to return.
    staff_id: str | None = Query(default=None),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    # `ge=1`: without a floor, `limit=-1` passed validation straight
    # through to SQLAlchemy's own LIMIT clause, which Postgres rejects
    # with a raw 500 ("LIMIT must not be negative") instead of a clean
    # 422 the already-present `le=200` gets for an out-of-range value.
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if staff_id:
        stmt = stmt.where(AuditLog.staff_id == staff_id)
    if date_from is not None:
        start, _ = ist_date_to_utc_bounds(date_from)
        stmt = stmt.where(AuditLog.created_at >= start)
    if date_to is not None:
        _, end = ist_date_to_utc_bounds(date_to)
        stmt = stmt.where(AuditLog.created_at < end)
    stmt = stmt.offset(offset).limit(limit)
    return list(db.execute(stmt).scalars().all())


@router.get("/stats", response_model=AuditLogStatsOut, dependencies=[Depends(require_owner)])
def audit_log_stats(db: Session = Depends(get_db)) -> dict:
    return service.get_stats(db)


@router.get("/facets", response_model=AuditLogFacetsOut, dependencies=[Depends(require_owner)])
def audit_log_facets(db: Session = Depends(get_db)) -> dict:
    return service.get_facets(db)
