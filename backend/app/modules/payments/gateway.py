"""Payment gateway interface + Razorpay implementation.

Ref: Master Plan Risk R2 — "Payment aggregator not confirmed before WP06
(D6/OQ1)... keep gateway calls behind a thin client interface" so a
stakeholder decision to use a different aggregator later touches this file
only. Razorpay is the working assumption (Open Question #1) pending that
confirmation.
"""
import hashlib
import hmac
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache

import httpx
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass
class GatewayOrder:
    gateway_order_id: str
    amount: int  # smallest currency unit (paise), as the gateway returns it
    currency: str


@dataclass
class GatewayRefund:
    gateway_refund_id: str
    amount: int  # paise
    status: str


class PaymentGateway(ABC):
    @abstractmethod
    def create_order(self, *, amount_rupees: float, receipt: str) -> GatewayOrder: ...

    @abstractmethod
    def verify_webhook_signature(self, *, payload_body: bytes, signature: str) -> bool: ...

    @abstractmethod
    def refund_payment(self, *, payment_id: str, amount_rupees: float) -> GatewayRefund:
        """Module 10.6 — refunds for prepaid orders go through the gateway's
        own refund process (WP12). A partial refund (a single returned
        line item, not the whole order) is the normal case here."""
        ...


def _raise_gateway_error(exc: httpx.HTTPError, *, action: str, context: dict) -> None:
    """A pentest pass found every Razorpay failure was reported as "could not
    reach the payment gateway — please try again shortly" — including a
    permanent rejection that retrying can never fix (wrong keys, an amount
    over what was captured). Combined with cancel-time refunds, an order
    Razorpay refuses to refund stayed stuck behind a message telling the
    customer or staff member to keep retrying.

    Only network failures, timeouts, 5xx and 429 are retryable (502). A
    401/403 means the keys are wrong — an operator problem (503). Any other
    4xx is Razorpay saying this specific request is invalid (409), with
    Razorpay's own description logged for whoever investigates."""
    response = getattr(exc, "response", None)
    code = response.status_code if response is not None else None
    description = ""
    if response is not None:
        try:
            description = response.json().get("error", {}).get("description", "")
        except ValueError:
            description = response.text[:200]
    logger.warning(
        f"razorpay_{action}_failed", extra={**context, "status": code, "description": description, "error": str(exc)}
    )
    if code in (401, 403):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "The payment gateway is not configured correctly. Please contact support.",
        ) from exc
    if code is not None and 400 <= code < 500 and code not in (408, 429):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The payment gateway rejected this request. Please contact support.",
        ) from exc
    raise HTTPException(
        status.HTTP_502_BAD_GATEWAY, "Could not reach the payment gateway — please try again shortly."
    ) from exc


def _already_refunded(exc: httpx.HTTPError) -> bool:
    response = getattr(exc, "response", None)
    if response is None or response.status_code != 400:
        return False
    try:
        description = response.json().get("error", {}).get("description", "").lower()
    except ValueError:
        return False
    return "fully refunded" in description or "already been refunded" in description


class RazorpayGateway(PaymentGateway):
    """Talks to Razorpay's REST API directly over httpx rather than pulling
    in the `razorpay` SDK — order creation and HMAC webhook verification
    are both a handful of lines, and doing it directly keeps this module's
    only dependency the one the rest of the app already has."""

    def __init__(self, key_id: str, key_secret: str, webhook_secret: str, base_url: str = "https://api.razorpay.com/v1"):
        self._BASE_URL = base_url.rstrip("/")
        self._key_id = key_id
        self._key_secret = key_secret
        self._webhook_secret = webhook_secret

    def create_order(self, *, amount_rupees: float, receipt: str) -> GatewayOrder:
        amount_paise = int(round(amount_rupees * 100))
        try:
            response = httpx.post(
                f"{self._BASE_URL}/orders",
                auth=(self._key_id, self._key_secret),
                # `payment_capture: 1` asks for auto-capture explicitly. Only
                # `payment.captured` confirms an order, so a payment left
                # merely *authorized* (the account's auto-capture setting
                # being off) would otherwise never confirm.
                json={"amount": amount_paise, "currency": "INR", "receipt": receipt, "payment_capture": 1},
                timeout=10.0,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            _raise_gateway_error(exc, action="create_order", context={"receipt": receipt})
        data = response.json()
        return GatewayOrder(gateway_order_id=data["id"], amount=data["amount"], currency=data["currency"])

    def verify_webhook_signature(self, *, payload_body: bytes, signature: str) -> bool:
        if not self._webhook_secret:
            # A pentest pass found that an unconfigured (empty-string)
            # webhook secret still produced a valid HMAC — of an empty
            # key, which anyone can replicate for any payload they
            # choose. That silently degraded "only the real Razorpay
            # can produce this signature" into "always true," letting a
            # forged payment.captured webhook confirm an order and clear
            # the cart with no real payment ever made. Fail closed
            # instead: no secret configured means no webhook delivery
            # can ever be treated as authentic, matching Risk R2's own
            # "Razorpay is provisional, pending stakeholder confirmation"
            # framing — an unconfigured gateway does nothing, it doesn't
            # trust everything.
            return False
        expected = hmac.new(self._webhook_secret.encode(), payload_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def refund_payment(self, *, payment_id: str, amount_rupees: float) -> GatewayRefund:
        amount_paise = int(round(amount_rupees * 100))
        try:
            response = httpx.post(
                f"{self._BASE_URL}/payments/{payment_id}/refund",
                auth=(self._key_id, self._key_secret),
                json={"amount": amount_paise},
                timeout=10.0,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            if _already_refunded(exc):
                # Razorpay says this payment is already fully refunded (e.g.
                # a retry after our own commit was lost): the customer has
                # their money, so treat it as done rather than an error
                # that could never clear.
                logger.warning("razorpay_refund_already_done", extra={"payment_id": payment_id})
                return GatewayRefund(gateway_refund_id="already_refunded", amount=amount_paise, status="already_refunded")
            _raise_gateway_error(exc, action="refund", context={"payment_id": payment_id})
        data = response.json()
        return GatewayRefund(gateway_refund_id=data["id"], amount=data["amount"], status=data.get("status", ""))


@lru_cache
def get_payment_gateway() -> PaymentGateway:
    settings = get_settings()
    return RazorpayGateway(
        key_id=settings.RAZORPAY_KEY_ID,
        key_secret=settings.RAZORPAY_KEY_SECRET,
        webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET,
        base_url=settings.RAZORPAY_API_BASE_URL,
    )
