"""RazorpayGateway.verify_webhook_signature — pure HMAC correctness, no
network involved."""
import hashlib
import hmac

from app.modules.payments.gateway import RazorpayGateway


def _gateway() -> RazorpayGateway:
    return RazorpayGateway(key_id="key_test", key_secret="secret_test", webhook_secret="whsec_test")


def test_valid_signature_accepted():
    gateway = _gateway()
    body = b'{"event": "payment.captured"}'
    signature = hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest()
    assert gateway.verify_webhook_signature(payload_body=body, signature=signature) is True


def test_tampered_body_rejected():
    gateway = _gateway()
    body = b'{"event": "payment.captured"}'
    signature = hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest()
    tampered_body = b'{"event": "payment.captured", "amount": 1}'
    assert gateway.verify_webhook_signature(payload_body=tampered_body, signature=signature) is False


def test_wrong_secret_rejected():
    gateway = _gateway()
    body = b'{"event": "payment.captured"}'
    signature = hmac.new(b"wrong_secret", body, hashlib.sha256).hexdigest()
    assert gateway.verify_webhook_signature(payload_body=body, signature=signature) is False


def test_gateway_posts_to_the_configured_base_url(monkeypatch):
    seen = {}

    class _Response:
        def raise_for_status(self): ...
        def json(self): return {"id": "order_x", "amount": 5000, "currency": "INR"}

    def fake_post(url, **kwargs):
        seen["url"] = url
        return _Response()

    monkeypatch.setattr("app.modules.payments.gateway.httpx.post", fake_post)
    gateway = RazorpayGateway(key_id="k", key_secret="s", webhook_secret="w", base_url="http://fake.local/v1/")
    assert gateway.create_order(amount_rupees=50, receipt="r").gateway_order_id == "order_x"
    assert seen["url"] == "http://fake.local/v1/orders"
