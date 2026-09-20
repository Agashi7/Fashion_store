"""Transactional audit hook.

Ref: Master Plan WP03-T11 — "Mutation and audit row commit or roll back
together (RBAC-3)". `record_audit` only ever calls `db.add()` and `db.flush()`
— it never calls `db.commit()`. The caller commits the audit row and its
business-mutation in one transaction; if anything after this call raises,
the whole session rolls back together and neither is persisted.
"""
import json
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import ist_today_utc_bounds
from app.modules.audit.models import AuditLog
from app.modules.staff.models import Staff


def _json_or_none(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, default=str)


def record_audit(
    db: Session,
    *,
    staff: Staff,
    action: str,
    entity_type: str,
    entity_id: str,
    before: dict | None = None,
    after: dict | None = None,
) -> AuditLog:
    """Stage an audit_log row on `db` in the same, still-open transaction as
    the mutation it documents. Does NOT commit — the caller must commit
    (or roll back) both together."""
    entry = AuditLog(
        staff_id=staff.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before_value_json=_json_or_none(before),
        after_value_json=_json_or_none(after),
    )
    db.add(entry)
    db.flush()  # assigns entry.id / surfaces constraint errors before commit
    return entry


def get_stats(db: Session) -> dict:
    """Real KPIs for the audit log admin page. There is no "failed
    operation" concept anywhere in this trail — `record_audit` only ever
    runs after its mutation already succeeded (RBAC-3: the audit row and
    the mutation it documents commit or roll back together) — so a
    delete-action count stands in as the real "risk to watch" figure
    instead of a permanently-zero failure count."""
    today_start, today_end = ist_today_utc_bounds()
    week_start = today_end - timedelta(days=7)

    total_logs = db.scalar(select(func.count()).select_from(AuditLog)) or 0
    today_logs = db.scalar(
        select(func.count()).select_from(AuditLog).where(
            AuditLog.created_at >= today_start, AuditLog.created_at < today_end
        )
    ) or 0
    delete_operations = db.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.action.like("%.delete"))
    ) or 0
    active_users_7d = db.scalar(
        select(func.count(func.distinct(AuditLog.staff_id))).where(
            AuditLog.created_at >= week_start, AuditLog.created_at < today_end
        )
    ) or 0
    return {
        "total_logs": total_logs,
        "today_logs": today_logs,
        "delete_operations": delete_operations,
        "active_users_7d": active_users_7d,
    }


def get_facets(db: Session) -> dict:
    """Real distinct entity_type/action values seen in the trail so far —
    powers the admin page's filter dropdowns without a hardcoded list
    that would drift as new modules start calling record_audit()."""
    entity_types = [
        row[0] for row in db.execute(select(AuditLog.entity_type).distinct().order_by(AuditLog.entity_type)).all()
    ]
    actions = [row[0] for row in db.execute(select(AuditLog.action).distinct().order_by(AuditLog.action)).all()]
    return {"entity_types": entity_types, "actions": actions}
