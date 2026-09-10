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

from app.core.config import get_settings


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


class RazorpayGateway(PaymentGateway):
    """Talks to Razorpay's REST API directly over httpx rather than pulling
    in the `razorpay` SDK — order creation and HMAC webhook verification
    are both a handful of lines, and doing it directly keeps this module's
    only dependency the one the rest of the app already has."""

    _BASE_URL = "https://api.razorpay.com/v1"

    def __init__(self, key_id: str, key_secret: str, webhook_secret: str):
        self._key_id = key_id
        self._key_secret = key_secret
        self._webhook_secret = webhook_secret

    def create_order(self, *, amount_rupees: float, receipt: str) -> GatewayOrder:
        amount_paise = int(round(amount_rupees * 100))
        response = httpx.post(
            f"{self._BASE_URL}/orders",
            auth=(self._key_id, self._key_secret),
            json={"amount": amount_paise, "currency": "INR", "receipt": receipt},
            timeout=10.0,
        )
        response.raise_for_status()
        data = response.json()
        return GatewayOrder(gateway_order_id=data["id"], amount=data["amount"], currency=data["currency"])

    def verify_webhook_signature(self, *, payload_body: bytes, signature: str) -> bool:
        expected = hmac.new(self._webhook_secret.encode(), payload_body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)

    def refund_payment(self, *, payment_id: str, amount_rupees: float) -> GatewayRefund:
        amount_paise = int(round(amount_rupees * 100))
        response = httpx.post(
            f"{self._BASE_URL}/payments/{payment_id}/refund",
            auth=(self._key_id, self._key_secret),
            json={"amount": amount_paise},
            timeout=10.0,
        )
        response.raise_for_status()
        data = response.json()
        return GatewayRefund(gateway_refund_id=data["id"], amount=data["amount"], status=data.get("status", ""))


@lru_cache
def get_payment_gateway() -> PaymentGateway:
    settings = get_settings()
    return RazorpayGateway(
        key_id=settings.RAZORPAY_KEY_ID,
        key_secret=settings.RAZORPAY_KEY_SECRET,
        webhook_secret=settings.RAZORPAY_WEBHOOK_SECRET,
    )
