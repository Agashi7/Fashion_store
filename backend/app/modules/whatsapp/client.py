"""WhatsApp Cloud API client.

Ref: Master Plan WP07-T37. Uses the official Cloud API (not Click-to-Chat)
per the Reconciled Spec's WhatsApp flow section — shop-initiated sends
need a backend-triggered call, which Click-to-Chat can't do.
"""
from abc import ABC, abstractmethod
from functools import lru_cache

import httpx

from app.core.config import get_settings
from app.modules.whatsapp.templates import get_template_spec


class WhatsAppSendError(Exception):
    """Raised on any non-2xx response from the Cloud API. Callers (the
    Celery task) decide whether that's worth retrying."""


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
        spec = get_template_spec(template_name)
        ordered_values = [str(params[key]) for key in spec.param_keys]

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
                        "language": {"code": "en"},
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
        return response.json()["messages"][0]["id"]


@lru_cache
def get_whatsapp_client() -> WhatsAppSender:
    settings = get_settings()
    return MetaWhatsAppClient(phone_number_id=settings.WHATSAPP_PHONE_NUMBER_ID, access_token=settings.WHATSAPP_ACCESS_TOKEN)
