"""Storefront analytics endpoints (F20) — see models.py's own note."""
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_any_staff
from app.modules.analytics import service
from app.modules.analytics.schemas import CustomerOverviewOut, OrderEventIn, VisitEventIn

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _client_ip(request: Request) -> str | None:
    """Best-effort — the IP rate limit (service.py's own comment on why)
    is defense-in-depth, not a security boundary, so trusting a
    same-shape-as-everyone-else X-Forwarded-For header behind a reverse
    proxy is an acceptable trade for actually working in that
    deployment shape; falls back to the direct connection otherwise."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


@router.post("/visit", status_code=status.HTTP_204_NO_CONTENT)
def record_visit(payload: VisitEventIn, request: Request, db: Session = Depends(get_db)) -> None:
    service.record_visit(db, visitor_id=payload.visitor_id, client_ip=_client_ip(request))


@router.post("/order-placed", status_code=status.HTTP_204_NO_CONTENT)
def record_order_placed(payload: OrderEventIn, request: Request, db: Session = Depends(get_db)) -> None:
    service.record_order_placed(
        db, visitor_id=payload.visitor_id, order_id=payload.order_id, client_ip=_client_ip(request)
    )


@router.get(
    "/customer-overview", response_model=CustomerOverviewOut, dependencies=[Depends(require_any_staff)]
)
def customer_overview(
    db: Session = Depends(get_db), days: int = Query(default=7, ge=1, le=90)
) -> CustomerOverviewOut:
    return service.get_customer_overview(db, days=days)
