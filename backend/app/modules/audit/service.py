"""Transactional audit hook.

Ref: Master Plan WP03-T11 — "Mutation and audit row commit or roll back
together (RBAC-3)". `record_audit` only ever calls `db.add()` and `db.flush()`
— it never calls `db.commit()`. The caller commits the audit row and its
business-mutation in one transaction; if anything after this call raises,
the whole session rolls back together and neither is persisted.
"""
import json
from typing import Any

from sqlalchemy.orm import Session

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
