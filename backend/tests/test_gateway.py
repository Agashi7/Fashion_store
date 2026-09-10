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
