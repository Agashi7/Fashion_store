from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    staff_id: str
    action: str
    entity_type: str
    entity_id: str
    before_value_json: str | None
    after_value_json: str | None
    created_at: datetime


class AuditLogStatsOut(BaseModel):
    total_logs: int
    today_logs: int
    delete_operations: int
    active_users_7d: int


class AuditLogFacetsOut(BaseModel):
    entity_types: list[str]
    actions: list[str]
