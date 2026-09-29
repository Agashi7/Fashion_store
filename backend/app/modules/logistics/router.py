"""COD reconciliation endpoints — Reconciled Spec Module 10.5.

Courier assignment (Module 10.4) lives on the orders router
(`PATCH /orders/admin/{order_id}/courier`) since it mutates the Order
row directly; this router only covers the new cod_remittances table.

Staff-authenticated rather than Owner-only: like catalog ops (WP10),
COD reconciliation is day-to-day fulfillment work, and Module 13.1 only
carves financial *reports* and payment/settings out of the Staff role.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_any_staff
from app.modules.audit.service import record_audit
from app.modules.logistics import service
from app.modules.logistics.models import CODRemittanceStatus
from app.modules.logistics.schemas import CODRemittanceOut, MarkCollectedIn, RecordRemittanceIn
from app.modules.staff.models import Staff

router = APIRouter(prefix="/logistics", tags=["logistics"], dependencies=[Depends(require_any_staff)])


@router.get("/cod-remittances", response_model=list[CODRemittanceOut])
def list_cod_remittances(
    db: Session = Depends(get_db),
    remittance_status: CODRemittanceStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[CODRemittanceOut]:
    return [CODRemittanceOut.model_validate(row) for row in service.list_remittances(db, status_filter=remittance_status, limit=limit, offset=offset)]


@router.get("/cod-remittances/{order_id}", response_model=CODRemittanceOut)
def get_cod_remittance(order_id: str, db: Session = Depends(get_db)) -> CODRemittanceOut:
    return CODRemittanceOut.model_validate(service.get_remittance_out(db, order_id))


@router.post("/cod-remittances/{order_id}/collect", response_model=CODRemittanceOut)
def mark_cod_collected(
    order_id: str,
    payload: MarkCollectedIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> CODRemittanceOut:
    result = service.mark_collected(
        db, order_id, collected_amount=payload.collected_amount, courier_partner=payload.courier_partner
    )
    record_audit(
        db, staff=acting_staff, action="cod_remittance.collect", entity_type="cod_remittance", entity_id=order_id,
        after={"collected_amount": payload.collected_amount, "courier_partner": payload.courier_partner},
    )
    db.commit()
    return CODRemittanceOut.model_validate(result)


@router.post("/cod-remittances/{order_id}/remit", response_model=CODRemittanceOut)
def record_cod_remittance(
    order_id: str,
    payload: RecordRemittanceIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> CODRemittanceOut:
    result = service.record_remittance(db, order_id, remitted_amount=payload.remitted_amount)
    record_audit(
        db, staff=acting_staff, action="cod_remittance.remit", entity_type="cod_remittance", entity_id=order_id,
        after={"remitted_amount": payload.remitted_amount, "status": result["status"].value},
    )
    db.commit()
    return CODRemittanceOut.model_validate(result)
