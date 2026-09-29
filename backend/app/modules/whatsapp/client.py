"""WhatsApp Cloud API client.

Ref: Master Plan WP07-T37. Uses the official Cloud API (not Click-to-Chat)
per the Reconciled Spec's WhatsApp flow section — shop-initiated sends
need a backend-triggered call, which Click-to-Chat can't do.
"""
import re
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

from app.core.config import get_settings
from app.modules.whatsapp.templates import get_template_spec

_WHITESPACE_RUN_RE = re.compile(r"\s+")


class WhatsAppSendError(Exception):
    """Raised on any non-2xx response from the Cloud API. Callers (the
    Celery task) decide whether that's worth retrying."""


class WhatsAppNotConfiguredError(WhatsAppSendError):
    """The WhatsApp credentials are missing. Permanent until an operator
    sets them, so — unlike a network blip — retrying can never help."""


def _sanitize_param_value(value: str) -> str:
    """Meta rejects a template body parameter that's empty, or that
    contains a newline/tab or more than four consecutive spaces — a
    pentest pass found `order_shipped`'s own `tracking_number` sent as
    `""` whenever a SHIPPED order somehow had no tracking number
    recorded yet (orders/notifications.py's own fallback), permanently
    failing all 3 retries and never notifying the customer their order
    shipped at all. A free-text value (a customer or product name) could
    carry the same problem. Collapses any run of whitespace, including
    newlines/tabs, down to a single space, and falls back to a
    placeholder rather than sending Meta something it always rejects."""
    cleaned = _WHITESPACE_RUN_RE.sub(" ", value).strip()
    return cleaned or "-"


class WhatsAppSender(ABC):
    @abstractmethod
    def send_template_message(self, *, to_phone: str, template_name: str, params: dict[str, str]) -> str:
        """Returns the provider's message id on success."""


class MetaWhatsAppClient(WhatsAppSender):
    _BASE_URL = "https://graph.facebook.com/v19.0"

    def __init__(self, phone_number_id: str, access_token: str):
        self._phone_number_id = phone_number_id
        self._access_token = access_token

    def send_template_message(self, *, to_phone: str, template_name: str, params: dict[str, str]) -> str:
        if not self._phone_number_id or not self._access_token:
            # A pentest pass found unset credentials produced an
            # "Illegal header value b'Bearer '" httpx error, reported as a
            # network failure and retried three times for nothing.
            raise WhatsAppNotConfiguredError(
                "WhatsApp is not configured (WHATSAPP_PHONE_NUMBER_ID / WHATSAPP_ACCESS_TOKEN unset)"
            )
        spec = get_template_spec(template_name)
        ordered_values = [_sanitize_param_value(str(params[key])) for key in spec.param_keys]

        try:
            response = httpx.post(
                f"{self._BASE_URL}/{self._phone_number_id}/messages",
                headers={"Authorization": f"Bearer {self._access_token}"},
                json={
                    "messaging_product": "whatsapp",
                    "to": to_phone.lstrip("+"),
                    "type": "template",
                    "template": {
                        "name": template_name,
                        "language": {"code": get_settings().WHATSAPP_TEMPLATE_LANGUAGE},
                        "components": [
                            {
                                "type": "body",
                                "parameters": [{"type": "text", "text": v} for v in ordered_values],
                            }
                        ]
                        if ordered_values
                        else [],
                    },
                },
                timeout=10.0,
            )
        except httpx.HTTPError as exc:
            # A pentest pass found a network-level failure (a connection
            # timeout, DNS failure, refused connection — anything short
            # of an actual HTTP response) wasn't caught here at all: it
            # propagated straight out of this call as a raw httpx
            # exception, past whatsapp/service.py::send_template's own
            # `except WhatsAppSendError` and past the Celery task's
            # identical handler, so `self.retry()` never ran. The
            # message stayed logged as QUEUED — not FAILED, not
            # retried, just silently abandoned. Wrapping every httpx
            # failure mode (not just a >=400 response) in
            # WhatsAppSendError routes it through the exact same
            # FAILED-and-retry path a bad response already takes.
            raise WhatsAppSendError(f"WhatsApp send failed (network error): {exc}") from exc
        if response.status_code >= 400:
            raise WhatsAppSendError(f"WhatsApp send failed ({response.status_code}): {response.text}")
        try:
            return response.json()["messages"][0]["id"]
        except (KeyError, IndexError, ValueError) as exc:
            # A pentest pass found a 2xx response missing the expected
            # `messages[0].id` shape (a malformed/unexpected body) raised
            # a raw KeyError/IndexError/JSONDecodeError here instead of
            # WhatsAppSendError — whatsapp/service.py::send_template's own
            # `except WhatsAppSendError` never caught it, so the log row
            # stayed at QUEUED forever with no retry and no FAILED status,
            # the same "silently abandoned" failure mode the network-error
            # fix above already closed for a different trigger.
            raise WhatsAppSendError(f"WhatsApp send succeeded but response was malformed: {exc}") from exc


@lru_cache
def get_whatsapp_client() -> WhatsAppSender:
    settings = get_settings()
    return MetaWhatsAppClient(phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID, access_token=settings.WHATSAPP_ACCESS_TOKEN)
