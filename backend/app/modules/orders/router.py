"""Order placement + self-service order management.

Route group: `(shop)/checkout/` (placement) and `(shop)/account/orders`
(Reconciled Spec Frontend route table) — Module 2.4/4.1/4.3.

Guest orders have no follow-up authenticated lookup endpoint in v1: a guest
has no session to prove which order is theirs, and neither source document
specifies a token-less "track my order" mechanism (e.g. order id + phone).
A guest's only view of their order is the `place_order` response itself
and the WhatsApp/SMS status notifications (Module 4.5) — a real gap worth
raising with the stakeholder if guest order tracking turns out to matter,
not something to invent an auth-bypass for here.
"""
from datetime import datetime

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_db, get_optional_customer, require_any_staff
from app.core.media import read_and_validate_image_upload, upload_image
from app.core.rate_limit import client_ip
from app.modules.audit.service import record_audit
from app.modules.cart.models import Cart
from app.modules.cart.router import get_current_cart
from app.modules.customers.models import Address, Customer
from app.modules.customers.schemas import AddressOut
from app.modules.orders import documents, service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.notifications import notify_order_status
from app.modules.orders.schemas import (
    AdminStatusUpdateIn,
    CourierAssignIn,
    ManualOrderCreateIn,
    OrderOut,
    PlaceOrderIn,
)
from app.modules.payments.gateway import PaymentGateway, get_payment_gateway
from app.modules.payments.models import Payment, PaymentType
from app.modules.products.models import ProductVariant
from app.modules.returns import service as returns_service
from app.modules.returns.models import ReturnReason
from app.modules.returns.schemas import ReturnOut
from app.modules.staff.models import Staff
from app.modules.wishlist.service import notify_restock_alerts

router = APIRouter(prefix="/orders", tags=["orders"])


def _to_out(db: Session, order: Order) -> OrderOut:
    items_out = service.build_order_line_items(db, order)
    payment = db.execute(select(Payment).where(Payment.order_id == order.id)).scalar_one_or_none()
    customer_phone = order.guest_phone
    if order.customer_id:
        customer = db.get(Customer, order.customer_id)
        if customer is not None:
            customer_phone = customer.phone
    return OrderOut(
        id=order.id,
        status=order.status,
        subtotal=float(order.subtotal),
        discount=float(order.discount),
        cgst_amount=float(order.cgst_amount),
        sgst_amount=float(order.sgst_amount),
        igst_amount=float(order.igst_amount),
        tax_type=order.tax_type,
        total=float(order.total),
        coupon_code=order.coupon_code,
        wallet_amount_used=float(order.wallet_amount_used),
        items=items_out,
        status_history=[
            {
                "status": log.status,
                "note": log.note,
                "changed_at": log.changed_at,
                "changed_by_staff_id": log.changed_by_staff_id,
            }
            for log in order.status_logs
        ],
        created_at=order.created_at,
        payment_type=payment.payment_type if payment else None,
        payment_status=payment.status if payment else None,
        razorpay_order_id=payment.razorpay_order_id if payment else None,
        courier_partner=order.courier_partner,
        tracking_number=order.tracking_number,
        awb_number=order.awb_number,
        customer_name=service.get_customer_display_name(db, order),
        customer_phone=customer_phone,
        shipping_address=AddressOut.model_validate(service.get_display_address(db, order)),
    )


def _notify_cancellation_refund(db: Session, order: Order) -> None:
    """The "refund processed" message for a gateway refund sent as part of a
    cancellation — only after the cancelling transaction has committed."""
    refund = getattr(order, "_gateway_refund", None)
    if refund is not None:
        returns_service.notify_refund_processed(db, order, refund[0])


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def place_order(
    payload: PlaceOrderIn,
    request: Request,
    cart: Cart = Depends(get_current_cart),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> OrderOut:
    order = service.place_order(db, cart=cart, customer=customer, payload=payload, client_ip=client_ip(request))
    return _to_out(db, order)


@router.get("/admin", response_model=list[OrderOut], dependencies=[Depends(require_any_staff)])
def admin_list_orders(
    db: Session = Depends(get_db),
    order_status: OrderStatus | None = Query(default=None, alias="status"),
    payment_type: PaymentType | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    pincode: str | None = None,
) -> list[OrderOut]:
    """Module 10.1 — WP08-T40 done-when: "A COD-by-route query returns the
    right set" — filter by payment_type=cod and pincode together to pull
    exactly that."""
    stmt = select(Order).options(selectinload(Order.items), selectinload(Order.status_logs))
    if order_status is not None:
        stmt = stmt.where(Order.status == order_status)
    if date_from is not None:
        stmt = stmt.where(Order.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Order.created_at <= date_to)
    if pincode is not None:
        stmt = stmt.join(Address, Order.address_id == Address.id).where(Address.pincode == pincode)
    if payment_type is not None:
        stmt = stmt.join(Payment, Payment.order_id == Order.id).where(Payment.payment_type == payment_type)
    stmt = stmt.order_by(Order.created_at.desc())
    orders = db.execute(stmt).scalars().unique().all()
    return [_to_out(db, o) for o in orders]


@router.post("/admin/manual", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def admin_create_manual_order(
    payload: ManualOrderCreateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> OrderOut:
    """Module 11.2 — a phone/WhatsApp order staff key in on a customer's
    behalf. Registered here, ahead of `/{order_id}` further down, per this
    file's own convention for literal `/admin/...` routes."""
    order, stock_before_by_variant = service.create_manual_order(db, staff_id=acting_staff.id, payload=payload)
    record_audit(
        db, staff=acting_staff, action="order.create_manual", entity_type="order", entity_id=order.id,
        after={"customer_phone": payload.customer_phone, "delivery_method": payload.delivery_method},
    )
    db.commit()
    service.finalize_manual_order(db, order, stock_before_by_variant)  # only after commit
    return _to_out(db, order)


@router.patch("/admin/{order_id}/status", response_model=OrderOut)
def admin_update_status(
    order_id: str,
    payload: AdminStatusUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
    gateway: PaymentGateway = Depends(get_payment_gateway),
) -> OrderOut:
    """Module 10.2 / WP08-T41 — ORD-4: `changed_by_staff_id` set on every
    staff-initiated change, in the same transaction as the audit_log row."""
    order = service.get_order_or_404(db, order_id)
    before_status = order.status
    if payload.status == OrderStatus.CANCELLED:
        # A captured payment goes back to the customer before the order is
        # cancelled — see service.refund_captured_payment_on_cancel.
        service.refund_captured_payment_on_cancel(db, order, gateway=gateway)
    service.transition_order_status(db, order, payload.status, staff_id=acting_staff.id, note=payload.note)
    restocked_variant_ids = getattr(order, "_pending_restock_variant_ids", None) or []
    record_audit(
        db, staff=acting_staff, action="order.status_update", entity_type="order", entity_id=order.id,
        before={"status": before_status.value}, after={"status": payload.status.value, "note": payload.note},
    )
    db.commit()
    db.refresh(order)
    notify_order_status(db, order)
    _notify_cancellation_refund(db, order)
    # See orders/service.py::transition_order_status's own comment on why
    # this fires here, after commit, rather than inside the cancellation
    # restock logic itself.
    for variant_id in restocked_variant_ids:
        variant = db.get(ProductVariant, variant_id)
        if variant is not None:
            notify_restock_alerts(db, variant)
    return _to_out(db, order)


@router.patch("/admin/{order_id}/courier", response_model=OrderOut)
def admin_assign_courier(
    order_id: str,
    payload: CourierAssignIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> OrderOut:
    """Module 10.4 — manual courier assignment, independent of the order
    status machine (an order can be re-assigned or corrected without a
    status transition)."""
    order = service.get_order_or_404(db, order_id)
    before = {
        "courier_partner": order.courier_partner, "tracking_number": order.tracking_number,
        "awb_number": order.awb_number,
    }
    service.assign_courier(
        db, order, courier_partner=payload.courier_partner,
        tracking_number=payload.tracking_number, awb_number=payload.awb_number,
    )
    record_audit(
        db, staff=acting_staff, action="order.assign_courier", entity_type="order", entity_id=order.id,
        before=before, after=payload.model_dump(),
    )
    db.commit()
    db.refresh(order)
    return _to_out(db, order)


@router.get("/admin/{order_id}/invoice.pdf", dependencies=[Depends(require_any_staff)])
def admin_invoice_pdf(order_id: str, db: Session = Depends(get_db)) -> Response:
    order = service.get_order_or_404(db, order_id)
    pdf_bytes = documents.render_invoice_pdf(db, order)
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.get("/admin/{order_id}/packing-slip.pdf", dependencies=[Depends(require_any_staff)])
def admin_packing_slip_pdf(order_id: str, db: Session = Depends(get_db)) -> Response:
    order = service.get_order_or_404(db, order_id)
    pdf_bytes = documents.render_packing_slip_pdf(db, order)
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.get("/admin/{order_id}/shipping-label.pdf", dependencies=[Depends(require_any_staff)])
def admin_shipping_label_pdf(order_id: str, db: Session = Depends(get_db)) -> Response:
    order = service.get_order_or_404(db, order_id)
    pdf_bytes = documents.render_shipping_label_pdf(db, order)
    return Response(content=pdf_bytes, media_type="application/pdf")


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: str, customer: Customer | None = Depends(get_optional_customer), db: Session = Depends(get_db)
) -> OrderOut:
    order = service.get_order_or_404(db, order_id)
    if customer is None or order.customer_id != customer.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    return _to_out(db, order)


@router.get("", response_model=list[OrderOut])
def list_my_orders(
    customer: Customer | None = Depends(get_optional_customer), db: Session = Depends(get_db)
) -> list[OrderOut]:
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    stmt = (
        select(Order)
        .options(selectinload(Order.items), selectinload(Order.status_logs))
        .where(Order.customer_id == customer.id)
        .order_by(Order.created_at.desc())
    )
    orders = db.execute(stmt).scalars().all()
    return [_to_out(db, o) for o in orders]


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(
    order_id: str,
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
    gateway: PaymentGateway = Depends(get_payment_gateway),
) -> OrderOut:
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    order = service.get_order_or_404(db, order_id)
    order = service.self_service_cancel(db, order, customer_id=customer.id, gateway=gateway)
    _notify_cancellation_refund(db, order)
    return _to_out(db, order)


@router.post("/{order_id}/return", response_model=ReturnOut, status_code=status.HTTP_201_CREATED)
async def request_return(
    order_id: str,
    order_item_id: str = Form(...),
    reason: ReturnReason = Form(...),
    photo: UploadFile | None = File(default=None),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
) -> ReturnOut:
    """Module 4.4 — matches the spec's own frontend route,
    `(shop)/account/orders/[id]/return`. The photo is optional in
    general but expected for damaged/wrong-item claims (Module 4.4)."""
    if customer is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    order = service.get_order_or_404(db, order_id)
    # A pentest pass found the photo used to upload to Cloudinary
    # *before* any ownership/eligibility check ran — a stranger's
    # request against someone else's order still got a 404, but only
    # after a file had already been stored in that victim order's
    # returns folder. Validating first means an ineligible request
    # never uploads anything at all.
    returns_service.validate_return_eligibility(
        db, order=order, customer_id=customer.id, order_item_id=order_item_id
    )
    photo_url = None
    if photo is not None:
        contents = await read_and_validate_image_upload(photo)
        photo_url = upload_image(contents, folder=f"returns/{order_id}")
    return ReturnOut.model_validate(returns_service.request_return(
        db, order=order, customer_id=customer.id, order_item_id=order_item_id, reason=reason, photo_url=photo_url,
    ))
