"""App-level field encryption for sensitive columns.

Used for `store_settings.bank_account_details` (Reconciled Spec Open
Question #4 — app-level encryption is the working assumption pending final
stakeholder confirmation; the interface here is deliberately narrow so
swapping to a secrets-manager-backed approach later touches one file).
"""
import base64
import hashlib
import json
from typing import Any

from cryptography.fernet import Fernet

from app.core.config import get_settings


def _fernet() -> Fernet:
    settings = get_settings()
    # Derive a valid 32-byte urlsafe-base64 Fernet key from the configured
    # secret so operators can set any sufficiently-long passphrase rather
    # than a raw Fernet key.
    digest = hashlib.sha256(settings.FIELD_ENCRYPTION_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_json(data: dict[str, Any]) -> str:
    return _fernet().encrypt(json.dumps(data).encode()).decode()


def decrypt_json(token: str) -> dict[str, Any]:
    return json.loads(_fernet().decrypt(token.encode()).decode())


def mask_account_number(account_number: str) -> str:
    if len(account_number) <= 4:
        return "*" * len(account_number)
    return "*" * (len(account_number) - 4) + account_number[-4:]
