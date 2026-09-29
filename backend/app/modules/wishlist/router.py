"""Wishlist endpoints — Reconciled Spec Module 1.8.

Registered-shoppers only ("Registered shoppers save items across
sessions/devices") — every endpoint here requires a real customer
account via `get_current_customer`, unlike cart, which also supports
guests.
"""
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.wishlist import service
from app.modules.wishlist.schemas import MoveToCartIn, WishlistAddIn, WishlistItemOut

router = APIRouter(prefix="/wishlist", tags=["wishlist"])


@router.get("", response_model=list[WishlistItemOut])
def list_my_wishlist(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)) -> list[WishlistItemOut]:
    return service.list_wishlist(db, customer.id)


@router.post("", response_model=WishlistItemOut)
def add_to_wishlist(
    payload: WishlistAddIn,
    response: Response,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> WishlistItemOut:
    # A pentest pass found this always answered 201 even when the
    # variant was already wishlisted and the call only updated its
    # notify flags — no fixed status_code on the route anymore so a
    # genuine new save can 201 and an update to an existing one 200.
    item, created = service.add_to_wishlist(db, customer_id=customer.id, payload=payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    result = service.wishlist_item_out(db, item)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Wishlist product is no longer available")
    return result


@router.delete("/{wishlist_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_wishlist(
    wishlist_id: str, customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)
) -> None:
    service.remove_from_wishlist(db, customer_id=customer.id, wishlist_id=wishlist_id)


@router.post("/{wishlist_id}/move-to-cart", status_code=status.HTTP_204_NO_CONTENT)
def move_to_cart(
    wishlist_id: str,
    payload: MoveToCartIn,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
) -> None:
    cart = cart_service.get_or_create_cart(db, customer=customer, guest_session_token=None)
    service.move_to_cart(db, customer_id=customer.id, wishlist_id=wishlist_id, cart=cart, quantity=payload.quantity)
