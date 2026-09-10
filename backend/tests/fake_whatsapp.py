"""A no-network stand-in for the WhatsApp Cloud API client."""
from app.modules.whatsapp.client import WhatsAppSender, WhatsAppSendError


class FakeWhatsAppSender(WhatsAppSender):
    def __init__(self):
        self.sent: list[dict] = []
        self.should_fail = False

    def send_template_message(self, *, to_phone: str, template_name: str, params: dict[str, str]) -> str:
        if self.should_fail:
            raise WhatsAppSendError("simulated failure")
        self.sent.append({"to_phone": to_phone, "template_name": template_name, "params": params})
        return "wamid.fake"
