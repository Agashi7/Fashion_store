"""Read-only audit trail — Owner-only (Reconciled Spec route
`(admin)/audit-log/`, Module 13.2)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_owner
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
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    stmt = stmt.offset(offset).limit(limit)
    return list(db.execute(stmt).scalars().all())


@router.get("/stats", response_model=AuditLogStatsOut, dependencies=[Depends(require_owner)])
def audit_log_stats(db: Session = Depends(get_db)) -> dict:
    return service.get_stats(db)


@router.get("/facets", response_model=AuditLogFacetsOut, dependencies=[Depends(require_owner)])
def audit_log_facets(db: Session = Depends(get_db)) -> dict:
    return service.get_facets(db)
