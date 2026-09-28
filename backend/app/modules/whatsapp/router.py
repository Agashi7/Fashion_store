"""WhatsApp Cloud API webhook — delivery-status callbacks + inbound
opt-out messages (F69).

Unauthenticated by design, same as payments/router.py's Razorpay
webhook: Meta calls this directly, and the signature check on the POST
route IS the authentication. The GET route is Meta's one-time
subscription handshake, done once when the webhook URL is registered in
the Meta App Dashboard.
"""
import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_settings
from app.modules.whatsapp import service

router = APIRouter(prefix="/whatsapp", tags=["whatsapp"])


@router.get("/webhook")
def verify_webhook_subscription(
    hub_mode: str = Query(default="", alias="hub.mode"),
    hub_verify_token: str = Query(default="", alias="hub.verify_token"),
    hub_challenge: str = Query(default="", alias="hub.challenge"),
) -> PlainTextResponse:
    settings = get_settings()
    configured_token = settings.WHATSAPP_WEBHOOK_VERIFY_TOKEN
    # Fails closed the same way the POST route's signature check does: an
    # unconfigured verify token must never make every subscription
    # attempt succeed by comparing against an empty string.
    if hub_mode != "subscribe" or not configured_token or not hmac.compare_digest(hub_verify_token, configured_token):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid verify token")
    return PlainTextResponse(hub_challenge)


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def receive_webhook(
    request: Request,
    db: Session = Depends(get_db),
    x_hub_signature_256: str = Header(default=""),
) -> dict:
    body = await request.body()
    service.handle_webhook_event(db, payload_body=body, signature=x_hub_signature_256)
    return {"status": "ok"}
