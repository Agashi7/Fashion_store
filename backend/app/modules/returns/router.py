"""Return / exchange queue — Reconciled Spec Module 4.4, 10.6.

The customer-facing "request a return" endpoint lives on the orders
router (`POST /orders/{order_id}/return`, matching the spec's own
frontend route `(shop)/account/orders/[id]/return`) since it's keyed off
an order the customer already has a handle on; this router covers
"list my returns" plus the admin queue and resolution actions
(`(admin)/returns/` in the spec's route table).
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_optional_customer, require_any_staff
from app.modules.audit.service import record_audit
from app.modules.customers.models import Customer
from app.modules.orders.models import Order
from app.modules.payments.gateway import PaymentGateway, get_payment_gateway
from app.modules.products.models import ProductVariant
from app.modules.returns import service
from app.modules.returns.models import ReturnStatus
from app.modules.returns.schemas import ReturnOut, ReturnResolveIn
from app.modules.returns.service import notify_refund_processed
from app.modules.staff.models import Staff
from app.modules.wishlist.service import notify_restock_alerts

router = APIRouter(prefix="/returns", tags=["returns"])


@router.get("", response_model=list[ReturnOut])
def list_my_returns(
    customer: Customer | None = Depends(get_optional_customer), db: Session = Depends(get_db)
) -> list[ReturnOut]:
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return [ReturnOut.model_validate(row) for row in service.list_customer_returns(db, customer.id)]


@router.get("/admin", response_model=list[ReturnOut], dependencies=[Depends(require_any_staff)])
def admin_list_returns(
    db: Session = Depends(get_db), return_status: ReturnStatus | None = Query(default=None, alias="status")
) -> list[ReturnOut]:
    return [ReturnOut.model_validate(row) for row in service.list_returns_admin(db, status_filter=return_status)]


@router.patch("/admin/{return_id}/resolve", response_model=ReturnOut)
def admin_resolve_return(
    return_id: str,
    payload: ReturnResolveIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
    gateway: PaymentGateway = Depends(get_payment_gateway),
) -> ReturnOut:
    before_status = service.get_return_or_404(db, return_id).status
    ret, refund_amount = service.resolve_return(
        db, return_id, approve=payload.approve, refund_type=payload.refund_type, note=payload.note,
        gateway=gateway, staff_id=acting_staff.id,
    )
    restocked_variant_id = getattr(ret, "_pending_restock_variant_id", None)
    record_audit(
        db, staff=acting_staff, action="return.resolve", entity_type="return", entity_id=ret.id,
        before={"status": before_status.value},
        after={"status": ret.status.value, "refund_type": ret.refund_type.value if ret.refund_type else None},
    )
    db.commit()
    db.refresh(ret)

    if ret.status == ReturnStatus.REFUNDED and refund_amount is not None:
        order = db.get(Order, ret.order_id)
        if order is not None:
            notify_refund_processed(db, order, refund_amount)  # only after commit
    # See returns/service.py::_restock_returned_item's own comment on why
    # this fires here, after commit, rather than inside resolve_return.
    if restocked_variant_id:
        variant = db.get(ProductVariant, restocked_variant_id)
        if variant is not None:
            notify_restock_alerts(db, variant)
    return ReturnOut.model_validate(ret)
