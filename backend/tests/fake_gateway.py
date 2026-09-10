"""A deterministic, no-network stand-in for the Razorpay gateway.

`RazorpayGateway` itself is exercised directly (not through this fake) for
the one thing worth testing without a network call: `verify_webhook_signature`'s
HMAC math. Everything that needs an actual "order" round-trip or webhook
flow uses this instead.
"""
import itertools

from app.modules.payments.gateway import GatewayOrder, GatewayRefund, PaymentGateway


class FakePaymentGateway(PaymentGateway):
    def __init__(self):
        self._counter = itertools.count(1)
        self.created_orders: list[GatewayOrder] = []
        self.refunds: list[GatewayRefund] = []
        self.signature_valid = True

    def create_order(self, *, amount_rupees: float, receipt: str) -> GatewayOrder:
        order = GatewayOrder(
            gateway_order_id=f"order_fake_{next(self._counter)}",
            amount=int(round(amount_rupees * 100)),
            currency="INR",
        )
        self.created_orders.append(order)
        return order

    def verify_webhook_signature(self, *, payload_body: bytes, signature: str) -> bool:
        return self.signature_valid

    def refund_payment(self, *, payment_id: str, amount_rupees: float) -> GatewayRefund:
        refund = GatewayRefund(
            gateway_refund_id=f"rfnd_fake_{next(self._counter)}",
            amount=int(round(amount_rupees * 100)),
            status="processed",
        )
        self.refunds.append(refund)
        return refund
