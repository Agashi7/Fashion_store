"""Coupon admin CRUD — Route group `(admin)/marketing/` (Module 12.1).

The customer-facing "apply this code to my cart" endpoint lives on the
cart router (`POST /cart/coupon`), since applying a coupon is a cart
operation; this router owns coupon definitions themselves.
"""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_any_staff
from app.modules.audit.service import record_audit
from app.modules.coupons import service
from app.modules.coupons.models import Coupon
from app.modules.coupons.schemas import CouponAnalyticsOut, CouponCreateIn, CouponOut, CouponUpdateIn
from app.modules.staff.models import Staff

router = APIRouter(prefix="/coupons", tags=["coupons"])


@router.get("", response_model=list[CouponOut], dependencies=[Depends(require_any_staff)])
def list_coupons(db: Session = Depends(get_db)) -> list[Coupon]:
    return list(db.execute(select(Coupon).order_by(Coupon.created_at.desc())).scalars().all())


@router.get("/analytics", response_model=CouponAnalyticsOut, dependencies=[Depends(require_any_staff)])
def get_coupon_analytics(
    db: Session = Depends(get_db), trend_days: int = Query(default=7, ge=1, le=90)
) -> CouponAnalyticsOut:
    return service.get_coupon_analytics(db, trend_days=trend_days)


@router.post("", response_model=CouponOut, status_code=status.HTTP_201_CREATED)
def create_coupon(
    payload: CouponCreateIn, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> Coupon:
    coupon = service.create_coupon(db, payload)
    record_audit(
        db, staff=acting_staff, action="coupon.create", entity_type="coupon",
        entity_id=coupon.id, after={"code": coupon.code, "value": float(coupon.value)},
    )
    db.commit()
    return coupon


@router.patch("/{coupon_id}", response_model=CouponOut)
def update_coupon(
    coupon_id: str,
    payload: CouponUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> Coupon:
    coupon = db.get(Coupon, coupon_id)
    if coupon is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Coupon not found")
    before_snapshot = {
        "min_order_value": float(coupon.min_order_value) if coupon.min_order_value is not None else None,
        "expires_at": coupon.expires_at.isoformat() if coupon.expires_at else None,
        "usage_limit": coupon.usage_limit, "per_user_limit": coupon.per_user_limit, "is_active": coupon.is_active,
    }
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(coupon, field, value)
    record_audit(
        db, staff=acting_staff, action="coupon.update", entity_type="coupon",
        entity_id=coupon.id, before=before_snapshot, after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    db.refresh(coupon)
    return coupon
