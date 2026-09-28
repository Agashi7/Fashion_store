"""Account Deletion & Data Export endpoints — Reconciled Spec Module 5.4.

Every `/data-requests/admin/*` endpoint is Owner-only, unlike the
`require_any_staff` used for catalog/order/content work elsewhere: an
export hands over a customer's full profile, order history, and
reviews in one file, and a deletion is a one-way anonymisation — both
are closer in kind to the "financial reports and sensitive settings"
Module 13.1 reserves for the Owner than to day-to-day fulfillment.
"""
import json

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db, require_owner
from app.modules.audit.service import record_audit
from app.modules.compliance import service
from app.modules.compliance.models import DataRequestStatus
from app.modules.compliance.schemas import DataRequestCreateIn, DataRequestOut, RejectDataRequestIn
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff

router = APIRouter(prefix="/data-requests", tags=["compliance"])


@router.post("", response_model=DataRequestOut, status_code=status.HTTP_201_CREATED)
def create_data_request(
    payload: DataRequestCreateIn, customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
) -> DataRequestOut:
    request = service.create_data_request(db, customer_id=customer.id, request_type=payload.type)
    return service.data_request_out(request)


@router.get("", response_model=list[DataRequestOut])
def list_my_data_requests(
    customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
) -> list[DataRequestOut]:
    return [service.data_request_out(r) for r in service.list_my_data_requests(db, customer.id)]


@router.delete("/{request_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_my_data_request(
    request_id: str, customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
) -> None:
    """A pentest pass found a customer had no way to withdraw a request
    of their own — see compliance/service.py::cancel_my_data_request."""
    service.cancel_my_data_request(db, request_id, customer_id=customer.id)


@router.get("/{request_id}/download")
def download_my_export(
    request_id: str, customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
) -> Response:
    """A pentest pass found the export flow never actually got the file
    to the customer it belongs to — see
    compliance/service.py::get_my_completed_export."""
    export_data = service.get_my_completed_export(db, request_id, customer_id=customer.id)
    return Response(
        content=json.dumps(export_data, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={
            "Content-Disposition": "attachment; filename=my-data-export.json",
            "Cache-Control": "no-store",
        },
    )


@router.get("/admin", response_model=list[DataRequestOut], dependencies=[Depends(require_owner)])
def admin_list_data_requests(
    db: Session = Depends(get_db), request_status: DataRequestStatus | None = Query(default=None, alias="status")
) -> list[DataRequestOut]:
    return [service.data_request_out(r) for r in service.list_data_requests_admin(db, status_filter=request_status)]


@router.post("/admin/{request_id}/export")
def admin_export_data_request(
    request_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_owner)
) -> Response:
    request, export_data = service.complete_export_request(db, request_id, staff_id=acting_staff.id)
    record_audit(
        db, staff=acting_staff, action="data_request.export", entity_type="data_request", entity_id=request.id,
        after={"customer_id": request.customer_id},
    )
    db.commit()
    db.refresh(request)
    return Response(
        content=json.dumps(export_data, indent=2, ensure_ascii=False),
        media_type="application/json",
        headers={
            "Content-Disposition": f"attachment; filename=customer-{request.customer_id}-export.json",
            "Cache-Control": "no-store",
        },
    )


@router.post("/admin/{request_id}/anonymize", response_model=DataRequestOut)
def admin_anonymize_data_request(
    request_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_owner)
) -> DataRequestOut:
    request = service.complete_deletion_request(db, request_id, staff_id=acting_staff.id)
    record_audit(
        db, staff=acting_staff, action="data_request.anonymize", entity_type="data_request", entity_id=request.id,
        after={"customer_id": request.customer_id},
    )
    db.commit()
    db.refresh(request)
    return service.data_request_out(request)


@router.patch("/admin/{request_id}/reject", response_model=DataRequestOut)
def admin_reject_data_request(
    request_id: str,
    payload: RejectDataRequestIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_owner),
) -> DataRequestOut:
    request = service.reject_data_request(db, request_id, staff_id=acting_staff.id, reason=payload.reason)
    record_audit(
        db, staff=acting_staff, action="data_request.reject", entity_type="data_request", entity_id=request.id,
        after={"reason": payload.reason},
    )
    db.commit()
    db.refresh(request)
    return service.data_request_out(request)
