"""Storefront analytics endpoints (F20) — see models.py's own note."""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_any_staff
from app.modules.analytics import service
from app.modules.analytics.models import AnalyticsEventType
from app.modules.analytics.schemas import CustomerOverviewOut, OrderEventIn, VisitEventIn

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.post("/visit", status_code=status.HTTP_204_NO_CONTENT)
def record_visit(payload: VisitEventIn, db: Session = Depends(get_db)) -> None:
    service.record_event(db, visitor_id=payload.visitor_id, event_type=AnalyticsEventType.VISIT)


@router.post("/order-placed", status_code=status.HTTP_204_NO_CONTENT)
def record_order_placed(payload: OrderEventIn, db: Session = Depends(get_db)) -> None:
    service.record_event(db, visitor_id=payload.visitor_id, event_type=AnalyticsEventType.ORDER_PLACED)


@router.get(
    "/customer-overview", response_model=CustomerOverviewOut, dependencies=[Depends(require_any_staff)]
)
def customer_overview(
    db: Session = Depends(get_db), days: int = Query(default=7, ge=1, le=90)
) -> CustomerOverviewOut:
    return service.get_customer_overview(db, days=days)
